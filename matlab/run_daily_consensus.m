function run_daily_consensus(job,folder)
% Independent native solves with measured battery energy as the boundary condition.
root=fileparts(fileparts(mfilename('fullpath')));
addpath(fullfile(root,'matlab','common'));
previous=pwd;
guard=onCleanup(@() restore(previous));
assert(~isfolder(folder)); mkdir(folder);
copyfile(job,fullfile(folder,'frozen_input'));
receipt=jsondecode(fileread(fullfile(job,'input_receipt.json')));
hours=jsondecode(fileread(fullfile(job,'hours.json')));
base=jsondecode(fileread(fullfile(root,'matlab','multiday_reference','compiled.json')));
soc=50*ones(1,4); frames={}; plans=[]; outputs=cell(numel(receipt.days),1);
try
for d=1:numel(receipt.days)
    h=hours((d-1)*24+(1:24)); s=h(1);
    day=fullfile(folder,sprintf('D%d',d)); mkdir(day);
    cfg=base; cfg.storage_initialization.contract='multiday_arrival_soc';
    cfg.storage_initialization.source='measured_day_boundary';
    cfg.storage_initialization.soc_percent=soc;
    cfg.storage_initialization.E_init_Wh=soc(:).*cfg.storage_initialization.E_capacity_Wh(:)/100;
    data=load(fullfile(job,receipt.days(d).file));
    names={'PV1','ResArea1','Gen1','WT1','Hospital','DESD1','DESD2','Gen2','ResArea2','DESD3','PV2','DESD4','CommCenter'};
    enabled=false(1,13);
    for i=1:13
        id=names{i};
        if startsWith(id,'DESD'), enabled(i)=ismember(string(id),string(s.connected_storage));
        elseif startsWith(id,'Gen'), enabled(i)=s.generators.(id);
        elseif isfield(s.eligible,id), enabled(i)=s.eligible.(id);
        else, enabled(i)=s.renewable_connected.(id);
        end
    end
    active=enabled;
    if ~any(active), active([1 2 4 5 9 11 13])=true; end
    cfg.consensus_active=active;
    % Complete communication graph on the active set; initAgents_f masks it.
    adj=ones(13)-eye(13); cfg.A_flat=repmat(adj(:),24,1);
    cfg.W_flat=ones(13*13*24,1)/13;
    for k=1:numel(cfg.components)
        p=cfg.components(k);on=enabled(strcmp(names,p.id));
        p.closed=double(on)*ones(24,1);p.enabled=p.closed;
        if startsWith(p.id,'PV')
            scale=arrayfun(@(x)x.renewable_factors.(p.id),h);
            data.PV_profile(p.forecast_row,:)=data.PV_profile(p.forecast_row,:).*reshape(scale,1,24);
        end
        p.power_scale=ones(24,1);p.effective_scale=p.closed;cfg.components(k)=p;
    end
    data.WT_profile=data.WT_profile.*reshape(arrayfun(@(x)x.renewable_factors.WT1,h)*enabled(4),size(data.WT_profile));
    save(fullfile(day,'forecast_input.mat'),'-struct','data');
    compiled=fullfile(day,'compiled.json');write(compiled,cfg);
    [mdl,~]=build_latest_v2_day(compiled,day);
    tie=s.grid_available && s.grid_tie_closed;
    add_stage03_tie(mdl,[tie tie],'[0 86400]');
    if ~tie,add_stage03_regulator(mdl,root,repmat(enabled(3),1,2),'[0 86400]');end
    set_param([mdl '/GridCurrent_Log'],'SampleTime','60');
    for i=[3 4 6 7 8 10 12]
        agent=[mdl '/' cfg.agent_order{i}]; port=get_param([agent '/Agent_Access_Enable'],'PortHandles');
        if enabled(i)~=active(i)
            line=get_param(port.Outport(1),'Line');dest=get_param(line,'DstPortHandle');delete_line(line);
            add_block('simulink/Sources/Constant',[agent '/ElectricalOff'],'Value','0');
            port=get_param([agent '/ElectricalOff'],'PortHandles');
            for dst=reshape(dest,1,[]),add_line(agent,port.Outport(1),dst);end
        end
        block=[agent '/MeasuredSwitch'];add_block([mdl '/GridCurrent_Log'],block,'VariableName',['DaySwitch_' names{i}]);
        tap=get_param(block,'PortHandles');add_line(agent,port.Outport(1),tap.Inport(1),'autorouting','on');
    end
    % Finite simulation-time ceiling also terminates a nonconverging optimizer.
    out=sim(Simulink.SimulationInput(mdl).setModelParameter('StopTime','3e6','CaptureErrors','on'));
    outputs{d}=fullfile(day,'simulation_output.mat');save(outputs{d},'out','-v7.3');
    assert(isempty(out.ErrorMessage),'%s',out.ErrorMessage);
    status=out.DayScheduleStatus.Data(end);
    write(fullfile(day,'consensus.json'),struct('status',status,'end_seconds',out.DayTime.Data(end),'active',active));
    assert(status==1 && abs(out.DayTime.Data(end)-86400)<1e-4,'Day %d native schedule status %g, effective seconds %g',d,status,out.DayTime.Data(end));
    offset=out.DayTime.Time(end)-out.DayTime.Data(end);T=table((0:60:86400)','VariableNames',{'seconds'});
    for key=reshape(string(out.who),1,[])
        if startsWith(key,["DayPowerW_" "DayVoltageV_" "DayCurrentA_" "DaySOCPercent_" "DaySwitch_"]) || key=="GridCurrent"
            signal=out.get(char(key));[delta,idx]=ismembertol(offset+T.seconds,signal.Time,1e-4,'DataScale',1);
            assert(all(delta),'Missing measured minutes: %s',key);T.(key)=signal.Data(idx);
        end
    end
    for k=1:4,soc(k)=T.(sprintf('DaySOCPercent_DESD%d',k))(end);end
    T.seconds=T.seconds+(d-1)*86400;
    if d<numel(receipt.days),T=T(1:end-1,:);end
    frames{d}=T;
    actual=evalin('base','data');plan=zeros(13,24);
    for k=1:numel(cfg.components)
        p=cfg.components(k);plan(strcmp(names,p.id),:)=actual.(p.forecast_field)(p.forecast_row,:);
    end
    plans=[plans plan];close_system(mdl,0);
    if bdIsLoaded('stage03island_lib'),close_system('stage03island_lib',0);end
end
T=vertcat(frames{:});writetable(T,fullfile(folder,'measured.csv'));
out=cell(size(outputs));for k=1:numel(out),saved=load(outputs{k},'out');out{k}=saved.out;end
save(fullfile(folder,'simulation_output.mat'),'out','-v7.3');
save(fullfile(folder,'applied_hours.mat'),'plans');copyfile(compiled,fullfile(folder,'compiled.json'));
write(fullfile(folder,'run.json'),struct('job',job,'error','','end_seconds',T.seconds(end),'dispatch','Native daily CoDEMS'));
catch ex
write(fullfile(folder,'run.json'),struct('job',job,'error',getReport(ex),'end_seconds',numel(frames)*86400));rethrow(ex)
end
end
function write(path,value)
f=fopen(path,'w');c=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(value));
end
function restore(previous)
if bdIsLoaded('simulator_uncertainty'),close_system('simulator_uncertainty',0);end
cd(previous)
end
