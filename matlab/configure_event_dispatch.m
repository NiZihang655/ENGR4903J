function events=configure_event_dispatch(mdl,agents,enabled,tie,day)
% Install a sampled feedback controller on the job copy of the physical model.
getbase=@(name) evalin('base',name);
cfg.enabled=logical(enabled); cfg.tie=logical(tie);
events=[true,any(diff(enabled,1,2)~=0,1) | diff(tie)~=0];
% The final hour provides a measured-state correction before midnight.
events(24)=events(24) || any(enabled([6 7 10 12],24));
cfg.events=events;
cfg.capacity=getbase('E_capacity(:)'); cfg.floor=getbase('E_min(:)'); cfg.ceiling=getbase('E_max(:)');
cfg.target=getbase('E_target(:)');
cfg.genMin=getbase('P_Gen_min(:)'); cfg.genMax=getbase('P_Gen_max(:)');
cfg.batMin=getbase('P_DESD_min(:)'); cfg.batMax=getbase('P_DESD_max(:)');
cfg.a=getbase('a(:)'); cfg.b=getbase('b(:)');
cfg.rho=getbase('rho1'); cfg.maxIterations=getbase('K_MAX');
cfg.genStep=getbase('eta_Gen'); cfg.batStep=getbase('eta_DESD');
cfg.upperStep=getbase('eta_mu1'); cfg.lowerStep=getbase('eta_mu2');
cfg.terminalStep=getbase('eta_mu_terminal'); cfg.priceStep=getbase('eta_lambda');
data=getbase('data'); cfg.fixed=zeros(13,24);
cfg.fixed([2 5 9 13],:)=data.Load_profile(1:4,:);
cfg.fixed([1 11],:)=-data.PV_profile(1:2,:); cfg.fixed(4,:)=-data.WT_profile(1,:);
% Fixed power is known at midnight, just like the first event dispatch.
% Pass the same hourly inputs into the native minute lookup immediately.
% Preserve the electrical access switches and downstream plant dynamics.
fixedLoad=[2 5 9 13]; renewable=[1 4 11];
for i=[fixedLoad renewable]
    physics=[mdl '/' agents{i} '/Physics'];
    hourly=cfg.fixed(i,:);
    if ismember(i,renewable), hourly=-hourly; end
    target=get_param([physics '/MATLAB Function'],'PortHandles');
    wire=get_param(target.Inport(1),'Line'); source=get_param(wire,'SrcPortHandle');
    assert(strcmp(get_param(get_param(source,'Parent'),'BlockType'),'DataStoreRead'), ...
        'Event:ProfileSource','Unexpected fixed-profile input in %s',physics);
    delete_line(physics,source,target.Inport(1));
    block=[physics '/EventFixedProfile'];
    add_block('simulink/Sources/Constant',block,'Value',mat2str(hourly,17),'VectorParams1D','off');
    ports=get_param(block,'PortHandles');
    add_line(physics,ports.Outport(1),target.Inport(1),'autorouting','on');
end
save(fullfile(day,'event_config.mat'),'cfg');
copyfile(fullfile(fileparts(mfilename('fullpath')),'event_dispatch.m'),day);
copyfile(fullfile(fileparts(mfilename('fullpath')),'terminal_power_trim.m'),day);

sf=sfroot;
% The event solver finishes synchronously at t=0. Start all electrical clocks
% on the same minute grid instead of waiting for the old day-ahead handshake.
set_param([mdl '/Data Store Memory'],'InitialValue','ActiveAgentMask');
set_param([mdl '/ScheduleStatus_Memory'],'InitialValue','1');
initFcn=get_param(mdl,'InitFcn');
set_param(mdl,'InitFcn',sprintf(['%s\nPVAgent_ready.InitialValue=''1''; ' ...
    'LoadAgent_ready.InitialValue=''1''; GenAgent_ready.InitialValue=''1'';'],initFcn));
for i=1:numel(agents)
    chart=sf.find('-isa','Stateflow.Chart','Path',[mdl '/' agents{i} '/Intelligence/Chart']);
    % Keep original fixed-profile initialization and clock handshakes. All
    % economic scheduling and message exchange now run in the event solver.
    init=chart.find('-isa','Stateflow.EMFunction','Name','init');
    init.Script=regexprep(init.Script,'end\s*$',['data_out.Lambda_Vector=zeros(1,24);' newline ...
        'data_out.DeltaP_Vector=zeros(1,24);' newline 'end']);
    schedule=chart.find('-isa','Stateflow.EMFunction','Name','schedule');
    schedule.Script=sprintf('function schedule()\nScheduling_done(agent_ID)=ActiveAgentMask(agent_ID);\nend');
end
controller=[mdl '/EventDispatch'];
add_block('simulink/User-Defined Functions/MATLAB Function',controller);
chart=sf.find('-isa','Stateflow.EMChart','Path',controller);
chart.ChartUpdate='DISCRETE'; chart.SampleTime='60';
% EventFolder is a model-workspace parameter so relocated job copies can be
% rebound without embedding paths in generated MATLAB code.
chart.Script=sprintf(['function [g1,g2,b1,b2,b3,b4,trim]=f(t,soc,EventFolder,Online,Capacity,TargetWh,Minimum,Maximum)\n' ...
    'coder.extrinsic(''event_dispatch'');\npersistent last plan\n' ...
    'if isempty(last), last=-1; plan=zeros(6,24); end\n' ...
    'h=min(23,max(0,floor((t+1e-4)/3600))); events=%s;\n' ...
    'if last~=h && events(h+1)\n' ...
    '  updated=zeros(6,24); updated=event_dispatch(h,soc,EventFolder);\n' ...
    '  plan(:,h+1:24)=updated(:,h+1:24);\nend\nlast=h;\n' ...
    'g1=plan(1,:);g2=plan(2,:);b1=plan(3,:);b2=plan(4,:);b3=plan(5,:);b4=plan(6,:);\n' ...
    'trim=terminal_power_trim(t,plan,soc,Online,Capacity,TargetWh,Minimum,Maximum);\nend'],mat2str(double(events)));
order=[3 8 6 7 10 12];
parameters=struct('EventFolder',double(char(day)),'Online',enabled(order,:), ...
    'Capacity',cfg.capacity,'TargetWh',cfg.target,'Minimum',[cfg.genMin;cfg.batMin],'Maximum',[cfg.genMax;cfg.batMax]);
for key=reshape(fieldnames(parameters),1,[])
    param=chart.find('-isa','Stateflow.Data','Name',key{1}); param.Scope='Parameter';
    assignin(get_param(mdl,'ModelWorkspace'),key{1},parameters.(key{1}));
end
add_line(mdl,'DayClock/1','EventDispatch/1');
add_block('simulink/Signal Routing/Mux',[mdl '/EventSOC'],'Inputs','4');
add_line(mdl,'EventSOC/1','EventDispatch/2');
add_block('simulink/Signal Routing/Demux',[mdl '/PowerTrims'],'Outputs','6');
add_line(mdl,'EventDispatch/7','PowerTrims/1');
add_block([mdl '/GridCurrent_Log'],[mdl '/TerminalTrim_Log'],'VariableName','DayTerminalTrimW','MaxDataPoints','inf');
add_line(mdl,'EventDispatch/7','TerminalTrim_Log/1');
for j=1:6
    agent=[mdl '/' agents{order(j)}]; tag=sprintf('EventPlan%d',j);
    goto=[mdl '/' tag]; add_block('simulink/Signal Routing/Goto',goto,'GotoTag',tag,'TagVisibility','global');
    add_line(mdl,sprintf('EventDispatch/%d',j),[tag '/1']);
    if j<=2
        logName=sprintf('DayDispatch_Gen%d',j);
        add_block([mdl '/GridCurrent_Log'],[mdl '/' logName],'VariableName',logName,'MaxDataPoints','1');
        add_line(mdl,sprintf('EventDispatch/%d',j),[logName '/1']);
    end
    if j==1, physics=[agent '/Infrastructure'];
    elseif j==2, physics=[agent '/Physics'];
    else, physics=[agent '/Control Layer']; end
    replaceInput(physics,[physics '/MATLAB Function'],tag);
    trim=sprintf('EventTrim%d',j);
    add_block('simulink/Signal Routing/Goto',[mdl '/' trim],'GotoTag',trim,'TagVisibility','global');
    add_line(mdl,sprintf('PowerTrims/%d',j),[trim '/1']);
    add_block('simulink/Signal Routing/From',[physics '/TerminalTrim'],'GotoTag',trim);
    lut=find_system(physics,'SearchDepth',1,'BlockType','Lookup_n-D','TableSource','Input port');
    assert(isscalar(lut)); ports=get_param(lut{1},'PortHandles');
    wire=get_param(ports.Outport(1),'Line'); dest=get_param(wire,'DstPortHandle'); delete_line(wire);
    sumBlock=[physics '/TrackedPower']; add_block('simulink/Math Operations/Sum',sumBlock,'Inputs','++');
    sumPorts=get_param(sumBlock,'PortHandles'); add_line(physics,ports.Outport(1),sumPorts.Inport(1));
    add_line(physics,'TerminalTrim/1','TrackedPower/2');
    for dst=reshape(dest,1,[]), add_line(physics,sumPorts.Outport(1),dst,'autorouting','on'); end
    if j<=2, continue; end
    k=j-2; monitor=sprintf('%s/Scopes/SOC Monitor DESD%d',mdl,k);
    feedback=sprintf('EventSOC%d',k);
    add_block('simulink/Signal Routing/Goto',[monitor '/' feedback],'GotoTag',feedback,'TagVisibility','global');
    add_line(monitor,'SOCPercent/1',[feedback '/1']);
    add_block('simulink/Signal Routing/From',[mdl '/' feedback],'GotoTag',feedback);
    add_line(mdl,[feedback '/1'],sprintf('EventSOC/%d',k));
    % A battery that has not arrived holds its declared arrival energy.
    % Once installed it holds its last measured energy while disconnected.
    sw=sprintf('EventStorageAccess%d',k);
    add_block('simulink/Signal Routing/Goto',[agent '/' sw],'GotoTag',sw,'TagVisibility','global');
    add_line(agent,'EffectiveAccess/1',[sw '/1']);
    replaceInput(monitor,[monitor '/AgentEnabled'],sw);
    log=sprintf('%s/Intelligence/DayDispatch_DESD%d_Log',agent,k);
    replaceInput([agent '/Intelligence'],log,tag);
end
end

function replaceInput(parent,block,tag)
port=get_param(block,'PortHandles'); line=get_param(port.Inport(1),'Line');
source=get_param(line,'SrcPortHandle'); delete_line(parent,source,port.Inport(1));
name=[parent '/From' tag]; add_block('simulink/Signal Routing/From',name,'GotoTag',tag);
from=get_param(name,'PortHandles'); add_line(parent,from.Outport(1),port.Inport(1),'autorouting','on');
end
