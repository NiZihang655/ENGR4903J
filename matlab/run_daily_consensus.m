function run_daily_consensus(job,folder)
% One continuous electrical simulation per day, with online event dispatch.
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
    h=hours((d-1)*24+(1:24));
    day=fullfile(folder,sprintf('D%d',d)); mkdir(day);
    cfg=base; cfg.storage_initialization.contract='multiday_arrival_soc';
    cfg.storage_initialization.source='measured_day_boundary';
    if ~isempty(receipt.daily_target_percent)
        cfg.event_target_percent=receipt.daily_target_percent;
        cfg.storage_initialization.E_target_Wh=cfg.storage_initialization.E_capacity_Wh*cfg.event_target_percent/100;
    end
    % A first arrival is isolated up to its scheduled connection, so its
    % measured initial energy can be set before this day's solve.
    for k=1:4
        id=sprintf('DESD%d',k);
        arrived=find(arrayfun(@(s)isfield(s.arrivals,id),h));
        if ~isempty(arrived)
            assert(isscalar(arrived),'Duplicate arrival for %s',id);
            assert(isequal(h(arrived).arrivals.(id),50),'Event:ArrivalSOC','First connection of %s requires 50%% SOC.',id);
            soc(k)=h(arrived).arrivals.(id);
        end
    end
    cfg.storage_initialization.soc_percent=soc;
    cfg.storage_initialization.E_init_Wh=soc(:).*cfg.storage_initialization.E_capacity_Wh(:)/100;
    data=load(fullfile(job,receipt.days(d).file));
    names={'PV1','ResArea1','Gen1','WT1','Hospital','DESD1','DESD2','Gen2','ResArea2','DESD3','PV2','DESD4','CommCenter'};
    enabled=false(13,24);
    for i=1:13
        id=names{i};
        if startsWith(id,'DESD'), connected=arrayfun(@(s)any(strcmp(id,string(s.connected_storage))),h);
        elseif startsWith(id,'Gen'), connected=arrayfun(@(s)s.generators.(id),h);
        elseif isfield(h(1).eligible,id), connected=arrayfun(@(s)s.eligible.(id),h);
        else, connected=arrayfun(@(s)s.renewable_factors.(id)>0,h);
        end
        enabled(i,:)=reshape(connected,1,24);
    end
    active=any(enabled,2).';
    if ~any(active), active([1 2 4 5 9 11 13])=true; end
    cfg.consensus_active=active;
    % The original hardware initialization requires a daily device registry.
    % The event controller builds its live graph from the current column.
    adj=ones(13)-eye(13); cfg.A_flat=repmat(adj(:),24,1);
    cfg.W_flat=ones(13*13*24,1)/13;
    for k=1:numel(cfg.components)
        p=cfg.components(k);
        p.closed=double(enabled(strcmp(names,p.id),:)).';p.enabled=p.closed;
        if startsWith(p.id,'PV')
            scale=arrayfun(@(x)x.renewable_factors.(p.id),h);
            data.PV_profile(p.forecast_row,:)=data.PV_profile(p.forecast_row,:).*reshape(scale,1,24);
        end
        p.power_scale=ones(24,1);p.effective_scale=p.closed;cfg.components(k)=p;
    end
    data.WT_profile=data.WT_profile.*reshape(arrayfun(@(x)x.renewable_factors.WT1,h),size(data.WT_profile));
    save(fullfile(day,'forecast_input.mat'),'-struct','data');
    compiled=fullfile(day,'compiled.json');write(compiled,cfg);
    [mdl,manifest]=build_latest_v2_day(compiled,day,true);
    tie=reshape([h.grid_available] & [h.grid_tie_closed],1,24);
    edges='0:3600:82800';
    add_stage03_tie(mdl,tie,edges);
    island=~tie & enabled(3,:);
    if any(island),add_stage03_regulator(mdl,root,island,edges,enabled(13,:));end
    set_param([mdl '/GridCurrent_Log'],'SampleTime','60');
    for i=[3 4 6 7 8 10 12]
        agent=[mdl '/' cfg.agent_order{i}]; port=get_param([agent '/Agent_Access_Enable'],'PortHandles');
        line=get_param(port.Outport(1),'Line');dest=get_param(line,'DstPortHandle');
        assert(numel(dest)==2,'Unexpected physical switch wiring in %s',agent);
        delete_line(line);
        add_block([mdl '/DayClock'],[agent '/AccessClock']);
        add_block([mdl '/TieCommand'],[agent '/HourlyAccess'],'Table',mat2str(double(enabled(i,:))));
        add_block('simulink/Math Operations/Product',[agent '/EffectiveAccess'],'Inputs','**');
        add_line(agent,'AccessClock/1','HourlyAccess/1');
        add_line(agent,'Agent_Access_Enable/1','EffectiveAccess/1');
        add_line(agent,'HourlyAccess/1','EffectiveAccess/2');
        port=get_param([agent '/EffectiveAccess'],'PortHandles');
        for dst=reshape(dest,1,[]),add_line(agent,port.Outport(1),dst);end
        block=[agent '/MeasuredSwitch'];add_block([mdl '/GridCurrent_Log'],block,'VariableName',['DaySwitch_' names{i}]);
        tap=get_param(block,'PortHandles');add_line(agent,port.Outport(1),tap.Inport(1),'autorouting','on');
    end
    events=configure_event_dispatch(mdl,cfg.agent_order,enabled,tie,day);
    save_system(mdl);
    % Each event solve has its own convergence limit.
    out=sim(Simulink.SimulationInput(mdl).setModelParameter('StopTime','3e6','CaptureErrors','on'));
    outputs{d}=fullfile(day,'simulation_output.mat');save(outputs{d},'out','-v7.3');
    assert(isempty(out.ErrorMessage),'%s',out.ErrorMessage);
    manifest.native_update_passed=true;
    manifest.algorithm_profile='event_triggered_consensus';
    write(fullfile(day,'model_build.json'),manifest);
    status=out.DayScheduleStatus.Data(end);
    assert(status==1 && abs(out.DayTime.Data(end)-86400)<1e-4,'Day %d native schedule status %g, effective seconds %g',d,status,out.DayTime.Data(end));
    offset=out.DayTime.Time(end)-out.DayTime.Data(end);
    assert(abs(offset)<1e-3,'Event:Clock','Physical clock did not start at midnight (offset %g s).',offset);
    T=table((0:60:86400)','VariableNames',{'seconds'});
    for key=reshape(string(out.who),1,[])
        if startsWith(key,["DayPowerW_" "DayVoltageV_" "DayCurrentA_" "DaySOCPercent_" "DaySwitch_"]) || key=="GridCurrent"
            signal=out.get(char(key));[delta,idx]=ismembertol(T.seconds,signal.Time,1e-4,'DataScale',1);
            assert(all(delta),'Missing measured minutes: %s',key);T.(key)=signal.Data(idx);
        end
    end
    % Ignore the duplicate pre/post-update interpretation at the exact edge.
    for i=1:numel(names)
        actualSwitch=T.(['DaySwitch_' names{i}]);
        stable=reshape(actualSwitch(1:end-1),60,24);
        assert(all(stable(2:end,:)==enabled(i,:),'all'), ...
            'Event:SwitchMismatch','D%d %s measured switch disagrees with the event table.',d,names{i});
    end
    for k=1:4,soc(k)=T.(sprintf('DaySOCPercent_DESD%d',k))(end);end
    trim=out.DayTerminalTrimW;
    [found,idx]=ismembertol(T.seconds,trim.Time,1e-4,'DataScale',1);
    assert(all(found),'Incomplete terminal tracking log.');
    if trim.IsTimeFirst, delta=reshape(trim.Data,[],6);
    else, delta=reshape(trim.Data,6,[]).'; end
    delta=delta(idx,:);
    assert(max(abs(sum(delta,2)))<1e-6,'Event:TrimBalance','Terminal tracking changed net power.');
    adjustable=[3 8 6 7 10 12];
    for j=1:6, T.(['DayTrimW_' names{adjustable(j)}])=delta(:,j); end
    for hour=find(events)-1
        event=jsondecode(fileread(fullfile(day,sprintf('event_%02d.json',hour))));
        assert(isequal(logical(event.online(:)),enabled(:,hour+1)) && ...
            logical(event.grid_tie)==tie(hour+1),'Event:Topology','Wrong event topology.');
    end
    T.seconds=T.seconds+(d-1)*86400;
    if d<numel(receipt.days),T=T(1:end-1,:);end
    frames{d}=T;
    actual=evalin('base','data');plan=zeros(13,24);
    for k=1:numel(cfg.components)
        p=cfg.components(k);plan(strcmp(names,p.id),:)=actual.(p.forecast_field)(p.forecast_row,:);
        profile=out.get(['DayTargetPower_' p.id]);
        assert(profile.Time(1)==0 && abs(profile.Data(1)-actual.(p.forecast_field)(p.forecast_row,1))<1e-6, ...
            'Event:StartupProfile','D%d %s starts with a different physical power target than the event plan.',d,p.id);
    end
    plan(4,:)=actual.WT_profile(1,:);
    for i=[3 8 6 7 10 12]
        signal=out.get(['DayDispatch_' names{i}]);
        plan(i,:)=reshape(signal.Data,1,24);
    end
    imbalance=sum(plan([1 3 4 6 7 8 10 11 12],:),1)-sum(plan([2 5 9 13],:),1);
    assert(all(abs(imbalance)<=0.1*sum(enabled,1)+1e-7),'Event:AppliedBalance', ...
        'Applied control plans exceed the consensus residual tolerance on D%d.',d);
    settings=load(fullfile(day,'event_config.mat'),'cfg'); c=settings.cfg;
    slot=min(24,1+floor((0:1440)/60));
    command=plan(adjustable,slot)+delta.';
    assert(all(command >= [c.genMin;c.batMin].*enabled(adjustable,slot)-1e-6,'all') && ...
        all(command <= [c.genMax;c.batMax].*enabled(adjustable,slot)+1e-6,'all'), ...
        'Event:TrimLimit','Terminal tracking exceeded device availability or output bounds.');
    write(fullfile(day,'consensus.json'),struct('status',status,'end_seconds',out.DayTime.Data(end), ...
        'hardware_registry',active,'event_hours',find(events)-1,'measured_end_soc_percent',soc, ...
        'target_soc_percent',100*c.target./c.capacity,'max_plan_imbalance_W',max(abs(imbalance)), ...
        'max_trim_net_W',max(abs(sum(delta,2)))));
    plans=[plans plan];close_system(mdl,0);
    if bdIsLoaded('stage03island_lib'),close_system('stage03island_lib',0);end
end
T=vertcat(frames{:});writetable(T,fullfile(folder,'measured.csv'));
out=cell(size(outputs));for k=1:numel(out),saved=load(outputs{k},'out');out{k}=saved.out;end
save(fullfile(folder,'simulation_output.mat'),'out','-v7.3');
save(fullfile(folder,'applied_hours.mat'),'plans');copyfile(compiled,fullfile(folder,'compiled.json'));
write(fullfile(folder,'run.json'),struct('job',job,'error','','end_seconds',T.seconds(end),'dispatch','Event-triggered CoDEMS'));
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
