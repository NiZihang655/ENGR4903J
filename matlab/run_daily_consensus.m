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
    h=hours((d-1)*24+(1:24));
    day=fullfile(folder,sprintf('D%d',d)); mkdir(day);
    cfg=base; cfg.storage_initialization.contract='multiday_arrival_soc';
    cfg.storage_initialization.source='measured_day_boundary';
    % A first arrival is isolated up to its scheduled connection, so its
    % measured initial energy can be set before this day's solve.
    for k=1:4
        id=sprintf('DESD%d',k);
        arrived=find(arrayfun(@(s)isfield(s.arrivals,id),h));
        if ~isempty(arrived)
            assert(isscalar(arrived),'Duplicate arrival for %s',id);
            assert(isequal(h(arrived).arrivals.(id),50),'SOC:Arrival','First connection of %s requires 50%% SOC.',id);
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
    % The daily mask only registers Stateflow ports. Each horizon column
    % uses initAgents_f's complete-graph weights on its own online subset.
    cfg.hourly_active=enabled;
    A=zeros(13,13,24); W=A;
    for j=1:24
        ids=find(enabled(:,j)); n=numel(ids);
        if n==0, continue; end
        A(ids,ids,j)=ones(n)-eye(n);
        W(ids,ids,j)=ones(n)/n;
    end
    cfg.A_flat=A(:);cfg.W_flat=W(:);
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
    [mdl,~]=build_latest_v2_day(compiled,day);
    tie=reshape([h.grid_available] & [h.grid_tie_closed],1,24);
    edges='0:3600:82800';
    add_stage03_tie(mdl,tie,edges);
    island=~tie & enabled(3,:);
    if any(island),add_stage03_regulator(mdl,root,island,edges);end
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
        if i~=4 && any(enabled(i,:)) && ~all(enabled(i,:))
            apply_hourly_bounds(mdl,agent,names{i},enabled(i,:));
        end
        block=[agent '/MeasuredSwitch'];add_block([mdl '/GridCurrent_Log'],block,'VariableName',['DaySwitch_' names{i}]);
        tap=get_param(block,'PortHandles');add_line(agent,port.Outport(1),tap.Inport(1),'autorouting','on');
    end
    % Observe the final 24-value schedule on each native chart's third port.
    for i=1:13
        if startsWith(names{i},'DESD'), continue; end % already instrumented
        parent=[mdl '/' cfg.agent_order{i} '/Intelligence'];
        ports=get_param([parent '/Chart'],'PortHandles');
        key=['DayDispatch_' names{i}];
        tap=add_block('simulink/Sinks/To Workspace',[parent '/' key '_Log'], ...
            'VariableName',key,'SaveFormat','Timeseries','SampleTime','60', ...
            'MaxDataPoints','1','Position',[1500 900 1700 940]);
        dest=get_param(tap,'PortHandles');
        add_line(parent,ports.Outport(3),dest.Inport(1),'autorouting','on');
    end
    save_system(mdl);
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
    % The TXT exporter samples the settled switch at one minute past the hour.
    for i=1:numel(names)
        actualSwitch=T.(['DaySwitch_' names{i}]);
        assert(isequal(double(actualSwitch(2:60:end)),double(enabled(i,:).')), ...
            'OpenLoop:SwitchMismatch','D%d %s measured switch disagrees with the event table.',d,names{i});
    end
    for k=1:4,soc(k)=T.(sprintf('DaySOCPercent_DESD%d',k))(end);end
    T.seconds=T.seconds+(d-1)*86400;
    if d<numel(receipt.days),T=T(1:end-1,:);end
    frames{d}=T;
    actual=evalin('base','data');plan=zeros(13,24);
    for k=1:numel(cfg.components)
        p=cfg.components(k);plan(strcmp(names,p.id),:)=actual.(p.forecast_field)(p.forecast_row,:);
    end
    % Keep applied_hours.mat as the original forecast contract for playback.
    dispatch=zeros(13,24);
    for i=1:13
        signal=out.get(['DayDispatch_' names{i}]);
        dispatch(i,:)=reshape(signal.Data,1,24);
    end
    signConvention=ones(1,13);signConvention([2 5 9 13])=-1;
    residual=signConvention*dispatch;
    assert(all(isfinite(dispatch(:))),'Nonfinite native schedule.');
    write(fullfile(day,'schedule_audit.json'),struct('nodes',{names}, ...
        'dispatch_W',dispatch,'balance_W',residual,'end_soc_pct',soc, ...
        'enabled',enabled,'max_abs_balance_W',max(abs(residual))));
    plans=[plans plan];close_system(mdl,0);
    if bdIsLoaded('stage03island_lib'),close_system('stage03island_lib',0);end
end
T=vertcat(frames{:});writetable(T,fullfile(folder,'measured.csv'));
out=cell(size(outputs));for k=1:numel(out),saved=load(outputs{k},'out');out{k}=saved.out;end
save(fullfile(folder,'simulation_output.mat'),'out','-v7.3');
save(fullfile(folder,'applied_hours.mat'),'plans');copyfile(compiled,fullfile(folder,'compiled.json'));
write(fullfile(folder,'run.json'),struct('job',job,'error','','end_seconds',T.seconds(end),'dispatch','Native daily CoDEMS','communication','hourly_stateflow'));
catch ex
write(fullfile(folder,'run.json'),struct('job',job,'error',getReport(ex),'end_seconds',numel(frames)*86400));rethrow(ex)
end
end
function apply_hourly_bounds(mdl,agent,id,enabled)
% Only the two limits of the existing per-hour projection are scaled.
% All consensus messages, gradients, SOC multipliers and stop tests stay native.
sf=sfroot;
chart=sf.find('-isa','Stateflow.Chart','Path',[agent '/Intelligence/Chart']);
assert(isscalar(chart),'Missing scheduling chart in %s',agent);
fn=chart.find('-isa','Stateflow.EMFunction','Name','schedule');
assert(isscalar(fn),'Missing scheduling function in %s',agent);
mask=['Available_' id];
ws=get_param(mdl,'ModelWorkspace');
assignin(ws,mask,double(enabled));
param=Stateflow.Data(chart);param.Name=mask;param.Scope='Parameter';
param.Props.Array.Size='[1 24]';
kind=regexprep(id,'\d+$','');
script=fn.Script;
for bound={'max','min'}
    token=sprintf('P_%s_%s(ID)',kind,bound{1});
    assert(count(script,token)==1,'Unexpected %s bound in %s',bound{1},agent);
    script=strrep(script,token,[token ' * ' mask '(j)']);
end
fn.Script=script;
end
function write(path,value)
f=fopen(path,'w');c=onCleanup(@()fclose(f));fprintf(f,'%s',jsonencode(value));
end
function restore(previous)
if bdIsLoaded('simulator_uncertainty'),close_system('simulator_uncertainty',0);end
cd(previous)
end
