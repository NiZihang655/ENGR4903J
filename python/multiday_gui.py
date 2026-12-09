"""Mouse-driven native Simulink scenario workbench. Run with py -3.11 python/multiday_gui.py."""
import json
import queue
import socket
import threading
import time
import argparse
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path

from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from scipy.io import loadmat
from bridge import send_frame, receive_frame
import multiday_panel as panel
import multiday_inputs as inputs

TITLE = "Simulink Workbench"
ENDPOINT = ("127.0.0.3", 18022)
# Display names, wire properties and their permitted devices.
FIELDS = {
    "Grid Available": ("grid","available",["GRID"]), "Grid Tie": ("grid","tie_closed",["GRID"]),
    "Renewable Scale": ("renewable","scale",["PV1","PV2","WT1"]),
    "Load Access": ("load","eligible",["Hospital","CommCenter","ResArea1","ResArea2"]),
    "Gen Available": ("generator","available",["Gen1","Gen2"]),
    "Standby Gen": ("generator","standby_allowed",["Emergency"]),
    "Battery Connect": ("storage","connected",[f"DESD{i}" for i in range(1,5)]),
    "Arrival SOC (%)": ("storage","arrival_soc",["DESD2","DESD3","DESD4"]),
    "Battery Power (W)": ("storage","power_w",[f"DESD{i}" for i in range(1,5)]),
    "Note": ("note","label",["Scenario"]),
}


def request(action, payload, emit):
    with socket.create_connection(ENDPOINT, timeout=5) as conn:
        conn.settimeout(600)
        send_frame(conn,dict(operation=action,scenario=payload))
        while True:
            frame=receive_frame(conn)
            emit(frame)
            if frame.get("terminal"):
                break


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def combo(parent, values, value, change=None, width=12):
    w=ttk.Combobox(parent,values=values,state="readonly",width=width)
    w.set(value)
    if change:
        w.bind("<<ComboboxSelected>>",lambda _:change(w.get()))
    return w


def button(parent, text, command):
    w=ttk.Button(parent,text=text,command=command)
    w.pack(side="left",padx=3,pady=3)
    return w


def forecast_pair(scene, day, device):
    field, row = panel.DEVICES[device]
    return {scope:loadmat(inputs.source(scene,scope))[field].reshape(-1,24)[row]
            for scope in (day,"shared")}


def date_strip(parent):
    """Keep later dates reachable even when the scene exceeds the window width."""
    viewport=tk.Canvas(parent,height=40,highlightthickness=0)
    viewport.pack(fill="x")
    scroll=ttk.Scrollbar(parent,orient="horizontal",command=viewport.xview)
    viewport.configure(xscrollcommand=scroll.set)
    frame=ttk.Frame(viewport)
    viewport.create_window(0,0,window=frame,anchor="nw")
    def fit(_):
        viewport.configure(height=frame.winfo_reqheight())
        viewport.configure(scrollregion=viewport.bbox("all"))
        if frame.winfo_reqwidth()>viewport.winfo_width():
            scroll.pack(fill="x",after=viewport)
        else:scroll.pack_forget()
    frame.bind("<Configure>",fit)
    viewport.bind("<Configure>",fit)
    return frame


summary = panel.event_summary


class Workbench:
    def __init__(self,root):
        self.root=root
        root.title(TITLE)
        root.geometry(f"{min(1400,root.winfo_screenwidth()-60)}x{min(850,root.winfo_screenheight()-100)}+15+15")
        self.frames=queue.Queue()
        self.busy=False
        self.stamp=None
        self.state={}
        self.job=""
        style=ttk.Style()
        style.theme_use("clam")
        style.configure(".",font=("Segoe UI",10))
        style.configure("TLabelframe.Label",font=("Segoe UI",11,"bold"),foreground="#154c59")
        style.configure("Treeview",rowheight=26)
        style.configure("Active.TButton",background="#b9e4db")
        style.configure("Pending.TButton",background="#ffd598")
        outer=ttk.Frame(root,padding=12);outer.pack(fill="both",expand=True)
        top=ttk.Frame(outer);top.pack(fill="x")
        ttk.Label(top,text="Scenario",font=("Segoe UI",17,"bold")).pack(side="left",padx=(0,18))
        self.template=combo(top,["5-Day Recovery","Custom"],"",self.choose_template,17)
        self.template.pack(side="left")
        ttk.Label(top,text="    Days").pack(side="left")
        button(top,"-",self.shrink)
        self.nd=ttk.Label(top);self.nd.pack(side="left")
        button(top,"+",lambda:self.send("md_plus"))
        ttk.Label(top,text="    Playback (s)").pack(side="left")
        self.seconds=combo(top,["60","120","240","600"],"120",lambda x:self.send("md_seconds "+x),6)
        self.seconds.pack(side="left")
        ttk.Label(top,text="Simulink",foreground="#087065").pack(side="right")
        self.tabs=date_strip(outer)
        mid=ttk.Panedwindow(outer,orient="horizontal");mid.pack(fill="both",expand=True)
        self.left=ttk.Labelframe(mid,padding=8);mid.add(self.left,weight=1)
        self.right=ttk.Labelframe(mid,padding=8);mid.add(self.right,weight=1)
        line=ttk.Frame(self.left);line.pack(fill="x")
        ttk.Label(line,text="Device").pack(side="left",padx=(0,5))
        self.device=combo(line,list(panel.DEVICES),"Hospital",lambda x:self.send("md_device "+x))
        self.device.pack(side="left")
        self.shared=tk.BooleanVar()
        ttk.Checkbutton(line,text="Edit Shared",variable=self.shared,command=self.labels).pack(side="right")
        self.fig=Figure(figsize=(5,2.6),dpi=100,layout="constrained")
        self.ax=self.fig.subplots()
        self.canvas=FigureCanvasTkAgg(self.fig,master=self.left)
        controls=ttk.Frame(self.left);controls.pack(side="bottom",fill="x")
        self.edit=button(controls,"Edit Forecast",lambda:self.send("md_edit "+self.scope()))
        button(controls,"Load",lambda:self.send("md_load "+self.scope()))
        button(controls,"Reset",lambda:self.send("md_inherit "+self.scope()))
        self.canvas.get_tk_widget().pack(fill="both",expand=True)
        self.table=ttk.Treeview(self.right,columns=("time","description","raw"),show="headings",height=8)
        for k,title,w in [("time","Time",55),("description","Event",245),("raw","Raw",260)]:
            self.table.heading(k,text=title);self.table.column(k,width=w,minwidth=50)
        bar=ttk.Frame(self.right);bar.pack(side="bottom",fill="x")
        button(bar,"Add",lambda:self.form(False))
        button(bar,"Edit",lambda:self.form(True))
        button(bar,"Delete",self.remove)
        horizontal=ttk.Scrollbar(self.right,orient="horizontal",command=self.table.xview)
        horizontal.pack(side="bottom",fill="x")
        self.table.column("raw",minwidth=280)
        self.table.configure(xscrollcommand=horizontal.set)
        scroll=ttk.Scrollbar(self.right,command=self.table.yview);scroll.pack(side="right",fill="y")
        self.table.configure(yscrollcommand=scroll.set);self.table.pack(fill="both",expand=True)
        footer=ttk.Frame(outer)
        footer.pack(side="bottom",fill="x",before=mid)
        timeline=ttk.Labelframe(footer,text="Timeline",padding=6);timeline.pack(fill="x",pady=6)
        self.timeline=tk.Listbox(timeline,height=4,font=("Segoe UI",10))
        timeline_scroll=ttk.Scrollbar(timeline,command=self.timeline.yview)
        timeline_scroll.pack(side="right",fill="y")
        self.timeline.configure(yscrollcommand=timeline_scroll.set)
        self.timeline.pack(fill="x")
        bottom=ttk.Frame(footer);bottom.pack(fill="x")
        button(bottom,"Check",lambda:self.send("md_check"))
        self.run=button(bottom,"Run",lambda:self.send("md_run"))
        button(bottom,"Stage TXT",lambda:self.send("md_export"))
        if any((panel.ROOT/"runs"/job/"verification.json").is_file()
               for job in (panel.BUNDLED_EVENT_JOB, "stage03_regulated_03")):
            button(bottom,"5-Day Demo",lambda:self.send("md_formal_results"))
        self.views=date_strip(footer)
        self.status=tk.StringVar(value="Ready")
        ttk.Label(footer,textvariable=self.status,wraplength=1050).pack(anchor="w")
        self.refresh()
        if not self.state:self.send("md_template")
        self.root.after(150,self.poll)

    def scope(self):
        return "shared" if self.shared.get() else self.state["day"]

    def labels(self):
        if not self.state:return
        scope=self.scope()
        pending=scope in self.state["sessions"] and inputs.session_status(self.state["sessions"][scope])=="pending_load"
        self.left.config(text=self.state["day"]+" Forecast"+(" - Load Pending" if pending else ""))
        if scope!="shared" and "shared" in self.state["sessions"] and inputs.session_status(self.state["sessions"]["shared"])=="pending_load":
            self.left.config(text=self.state["day"]+" Forecast - Shared Load Pending")

    def choose_template(self,value):
        if not self.busy and messagebox.askyesno("Scenario","Replace current scenario draft?",parent=self.root):
            self.send("md_template" if value=="5-Day Recovery" else "md_new 2")
        else:self.refresh(True)

    def shrink(self):
        if self.busy or not self.state:return
        scene=self.state["scene"];n=scene["days"]-1
        if n<1:return
        changes=inputs.resize(scene,n)
        lines=["Forecast  "+x for x in changes["removed_profiles"]]+["  ".join(r) for r in changes["removed_events"]]
        if f"D{n+1}" in self.state["sessions"]:lines.append("Editor D"+str(n+1))
        if not lines or messagebox.askyesno("Shorten Scenario",f"Shorten to {n} days? Removed items:\n"+"\n".join(lines),parent=self.root):
            self.send(f"md_resize {n}")

    def send(self,action,payload=None):
        if self.busy:return
        if action=="md_run" and panel._pending_labels(self.state)[0]:
            self.status.set("Pending forecast: click Load first");return
        self.busy=True;self.action=action;self.started=time.monotonic();self.job=""
        self.status.set("Submitting")
        def worker():
            try:request(action,payload or {},self.frames.put)
            except Exception as exc:self.frames.put(dict(terminal=True,status="Connection failed",error=str(exc)))
        threading.Thread(target=worker,daemon=True).start()

    def poll(self):
        try:
            while not self.frames.empty():
                f=self.frames.get();self.job=f.get("job_id",self.job)
                self.status.set("  ".join(str(x) for x in [f.get("txt_status", f.get("status")),self.job[:8] if self.job and self.job[:8] not in (f.get("txt_status") or f.get("status","")) else "",f.get("error") or f.get("native_results_error","")] if x))
                if f.get("terminal"):
                    self.busy=False;self.refresh(True)
            if self.busy and self.action=="md_run":
                self.status.set(f"Running ({int(time.monotonic()-self.started)} s)  Job  {self.job or 'Submitting'}")
            if time.monotonic()>getattr(self,"next_refresh",0):
                self.refresh();self.next_refresh=time.monotonic()+1
        except (OSError,ValueError,KeyError) as exc:
            self.status.set(f"Read failed: {exc}")
        finally:self.root.after(150,self.poll)

    def refresh(self,force=False):
        if not panel.DRAFT.exists():return
        state=read(panel.DRAFT);scene=state["scene"];day=state["day"]
        badges=[panel._day_badge(state,f"D{i}") for i in range(1,scene["days"]+1)]
        result=panel.DRAFT.parent/"result.json"
        stamp=(panel.DRAFT.stat().st_mtime_ns,tuple(badges),tuple(panel._pending_labels(state)[0]),result.stat().st_mtime_ns if result.exists() else 0)
        if not force and stamp==self.stamp:return
        self.stamp=stamp;self.state=state
        self.template.set(panel.template_label(state));self.seconds.set(f"{scene['playback_ms']/1000:g}")
        self.nd.config(text=str(scene["days"]));self.device.set(state["device"]);self.labels()
        for w in self.tabs.winfo_children():w.destroy()
        for i,badge in enumerate(badges,1):
            d=f"D{i}";b=button(self.tabs,d+(f" ({badge})" if badge else ""),lambda v=d:self.send("md_day "+v))
            b.config(style="Pending.TButton" if "Pending" in badge else "Active.TButton" if d==day else "TButton")
        self.run.config(text=f"Run {scene['days']} Days")
        self.right.config(text=day+" Events")
        self.rows=panel.day_rows(scene,day)
        self.table.delete(*self.table.get_children())
        for i,row in enumerate(self.rows):self.table.insert("", "end",iid=str(i),values=(row[0].split()[1],summary(row),"  ".join(row[1:])))
        ax=self.ax;ax.clear()
        curves=forecast_pair(scene,day,state["device"])
        for scope,line,color,width in [(day,"-","#106e70",2.7),("shared","--","#d28b38",1.6)]:
            y=curves[scope]
            ax.plot(range(24),y,line,color=color,lw=width,label="Shared" if scope=="shared" else day)
        ax.set_ylabel("Power (W)");ax.set_xlim(0,23);ax.set_xticks([0,4,8,12,16,20,23],["00:00","04:00","08:00","12:00","16:00","20:00","23:00"])
        ax.tick_params(labelsize=8);ax.grid(axis="y",alpha=.2);ax.legend(prop={"family":"Segoe UI","size":9})
        self.canvas.draw_idle()
        self.timeline.delete(0,"end")
        for d in scene["overrides"]:self.timeline.insert("end",d+"   Custom forecast")
        for text in panel.build_timeline_lines(scene,inputs.validate(scene)):self.timeline.insert("end",text)
        for w in self.views.winfo_children():w.destroy()
        if result.exists():
            folder=Path(read(result)["native_directory"])
            receipt=folder/"frozen_input/input_receipt.json"
            if receipt.exists():
                ttk.Label(self.views,text="Results  "+read(result)["job_id"][:8]).pack(side="left")
                for v in ["all"]+[f"D{i+1}" for i in range(len(read(receipt)["days"]))]:
                    button(self.views,"All" if v=="all" else v,lambda scope=v:self.send("md_results "+scope))

    def selected(self):
        sel=self.table.selection()
        return int(sel[0]) if sel else None

    def remove(self):
        i=self.selected()
        if i is not None:self.send(f"md_del {i+1}")

    def form(self,editing):
        if self.busy:return
        idx=self.selected() if editing else None
        if editing and idx is None:return
        day=self.state["day"]
        row=self.rows[idx] if editing else [day+" 00:00","note","Scenario","label",""]
        win=tk.Toplevel(self.root);win.title("Edit Event" if editing else "Add Event");win.transient(self.root);win.grab_set()
        def field(label,w):
            ttk.Label(win,text=label).pack(anchor="w",padx=18,pady=(7,0));w.pack(fill="x",padx=18)
            return w
        hour=field("Time",combo(win,[f"{i:02}:00" for i in range(24)],row[0].split()[1]))
        key=next(k for k,(t,p,_) in FIELDS.items() if (t,p)==(row[1],row[3]))
        kind=field("Type",combo(win,list(FIELDS),key))
        obj=field("Device",combo(win,[],row[2]))
        value=field("Value",ttk.Combobox(win,width=34))
        def options(initial=False):
            _,prop,ids=FIELDS[kind.get()];obj.config(values=ids);obj.set(row[2] if initial else ids[0])
            boolean=prop in {"eligible","available","tie_closed","standby_allowed","connected"}
            vals=["On","Off"] if boolean else {"scale":["1","0.5","0"],"arrival_soc":["50"],"power_w":["0","400","-400"],"label":["Restore","Isolate"]}[prop]
            value.config(values=vals,state="readonly" if boolean or prop=="arrival_soc" else "normal")
            selected=vals[0]
            if initial and prop!="arrival_soc":
                selected={"true":"On","false":"Off"}.get(row[4],row[4]) if boolean else row[4]
            value.set(selected)
        options(True);kind.bind("<<ComboboxSelected>>",lambda _:options())
        def save():
            t,p,_=FIELDS[kind.get()]
            entry=value.get()
            if p in {"eligible","available","tie_closed","standby_allowed","connected"}:
                entry={"On":"true","Off":"false"}[entry]
            rows=list(self.rows);new=[day+" "+hour.get(),t,obj.get(),p,entry]
            if editing:rows[idx]=new
            else:rows.append(new)
            win.destroy();self.send("md_day "+day,{"event_table":rows})
        ttk.Button(win,text="Save",command=save).pack(pady=14)


def main():
    import ctypes
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inspect",action="store_true",help="print current plot inputs without opening a window")
    if parser.parse_args().inspect:
        state=read(panel.DRAFT)
        print(json.dumps({k:v.tolist() for k,v in forecast_pair(state["scene"],state["day"],state["device"]).items()}))
        return
    # Reserve the process slot before Tk creates its top-level window.
    from ctypes import wintypes
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.CreateMutexW.argtypes=[wintypes.LPVOID,wintypes.BOOL,wintypes.LPCWSTR]
    kernel.CreateMutexW.restype=wintypes.HANDLE
    mutex=kernel.CreateMutexW(None,False,"Local\\ENGR4903_Multiday_Workbench")
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    existing=ctypes.get_last_error()==183
    handle=ctypes.windll.user32.FindWindowW(None,TITLE)
    if existing and not handle:
        for _ in range(50):
            time.sleep(.1)
            handle=ctypes.windll.user32.FindWindowW(None,TITLE)
            if handle:break
        if not handle:return
    if handle:
        ctypes.windll.user32.ShowWindow(handle,9);ctypes.windll.user32.SetForegroundWindow(handle);return
    root=tk.Tk();Workbench(root);root.mainloop()


if __name__=="__main__":
    main()
