function [mdl,manifest] = build_latest_v2_day(compiledFile,outputDir)
% Modify only a job-local copy of the latest v2 model, using native APIs.
check_day_requirements(true);
root=fileparts(fileparts(mfilename('fullpath')));
source=getenv('ENGR4903_MODEL_SOURCE');
if isempty(source), source=fullfile(root,'simulink'); end
cfg=read_day_configuration(compiledFile);
mdl='simulator_uncertainty';
if bdIsLoaded(mdl), close_system(mdl,0); end
if ~isfolder(outputDir), mkdir(outputDir); end
target=fullfile(outputDir,[mdl '.slx']);
assert(~isfile(target),'LatestV2:Exists','Refusing to overwrite a job model.');
copyfile(fullfile(source,[mdl '.slx']),target);
copyfile(fullfile(source,'Resources'),fullfile(outputDir,'Resources'));
copyfile(fullfile(source,'*.m'),outputDir);
mkdir(fullfile(outputDir,'Output'));
forecast=fullfile(outputDir,'forecast_input.mat');
if ~isfile(forecast)
    forecast=fullfile(source,'Output','forecasted_data_1h.mat');
end
copyfile(forecast,fullfile(outputDir,'Output','forecasted_data_1h.mat'));
copyfile(fullfile(root,'matlab','apply_latest_v2_day.m'),outputDir);
common=fullfile(root,'matlab','common');
for name={'prepare_day_inputs.m','read_day_configuration.m','weight_day_messages.m','apply_initial_soc.m'}
    copyfile(fullfile(common,name{1}),outputDir);
end
addpath(source,'-end');
cd(outputDir);
load_system(target);
assert(strcmp(get_param(mdl,'FileName'),target),'LatestV2:ModelPath','Loaded model is not the job copy.');
workspace=get_param(mdl,'ModelWorkspace');
assignin(workspace,'DayJobConfiguration',struct('compiled_file',char(compiledFile), ...
    'output_dir',char(outputDir),'forecast_file',fullfile(outputDir,'Output','forecasted_data_1h.mat')));
config=[mdl '/Microgrid_Configuration'];
activeNames=get_param(config,'MaskNames');
for k=1:13
    % Scenario defaults all agents on; change the job copy only.
    state='on';
    if isfield(cfg,'consensus_active') && ~cfg.consensus_active(k), state='off'; end
    set_param(config,activeNames{k},state);
end
if isfield(cfg,'hourly_active')
    % Registration only. Even a blackout needs a valid initialization graph.
    set_param(config,'AdjacencyConfig',mat2str(ones(13)-eye(13)));
else
    set_param(config,'AdjacencyConfig',mat2str(cfg.A(:,:,1)));
end
set_param(mdl,'InitFcn',sprintf('initAgents_f; apply_latest_v2_day(''%s'');',mdl), ...
    'StopTime','inf','ReturnWorkspaceOutputs','on','FastRestart','off');
evalin('base',sprintf('initAgents_f; apply_latest_v2_day(''%s'');',mdl));
manifest=struct('model',target,'source',fullfile(source,[mdl '.slx']), ...
    'communication_adapters',0,'controlled_existing_switches',0,'native_update_passed',false);

sf=sfroot;
if ~isfield(cfg,'consensus_active') || isfield(cfg,'hourly_active')
for k=1:13
    adapter=[mdl '/' cfg.agent_order{k} '/Intelligence/Read_block/CommAdapter'];
    chart=sf.find('-isa','Stateflow.EMChart','Path',adapter);
    assert(numel(chart)==1,'LatestV2:Adapter','Missing communication adapter: %s',adapter);
    header=regexp(chart.Script,'function y = fcn\(u, W, (\w+)\)','tokens','once');
    assert(~isempty(header),'LatestV2:Signature','Unexpected adapter signature.');
    signature='function y = fcn'; tail='';
    if k==1
        signature='function [y, probe] = fcn';
        % Weights, original neighbor message, and actual weighted contribution.
        tail='probe=[reshape(W(1,2,:),1,24),u(2).Lambda_Vector,y(2).Lambda_Vector];';
    end
    chart.Script=sprintf('%s(u,W,%s)\ny=weight_day_messages(u,W,%d);\n%s\nend\n', ...
        signature,header{1},k,tail);
    parameter=chart.find('-isa','Stateflow.Data','Name','W');
    assert(numel(parameter)==1,'LatestV2:Parameter','Missing W parameter.');
    parameter.Props.Array.Size='[13 13 24]';
    manifest.communication_adapters=manifest.communication_adapters+1;
    write(fullfile(outputDir,'build_progress.json'),struct('stage','communication','completed',k,'total',13));
    if k==1
        parent=get_param(adapter,'Parent');
        tap=[parent '/DayCommunicationProbe'];
        add_block('simulink/Sinks/To Workspace',tap,'VariableName','DayCommProbe', ...
            'SaveFormat','Timeseries','MaxDataPoints','20000','Decimation','100', ...
            'Position',[510 10 670 40]);
        add_line(parent,'CommAdapter/2','DayCommunicationProbe/1');
    end
end

end % Legacy daily jobs without hourly_active retain their original adapters.
% The original clock is enabled by actual scheduling readiness, not wall time.
add_block([mdl '/PVAgent1/Physics/Enabled Clock'],[mdl '/DayClock'], ...
    'Position',[40 40 100 85]);
clock=get_param([mdl '/DayClock'],'PortHandles');
addTap(mdl,clock.Outport(1),'DayTime',-1,[140 40 270 70]);
set_param([mdl '/DayTime_Log'],'MaxDataPoints','inf');
add_block('simulink/Sources/Constant',[mdl '/DayEnd'],'Value','86400','Position',[40 120 100 150]);
add_block('simulink/Logic and Bit Operations/Relational Operator',[mdl '/DayComplete'], ...
    'Operator','>=','Position',[150 100 190 145]);
add_block('simulink/Sinks/Stop Simulation',[mdl '/DayStop'],'Position',[250 110 310 140]);
add_line(mdl,'DayClock/1','DayComplete/1');
add_line(mdl,'DayEnd/1','DayComplete/2'); add_line(mdl,'DayComplete/1','DayStop/1');

for k=1:numel(cfg.components)
    p=cfg.components(k); agent=[mdl '/' p.agent]; physics=[agent '/Physics'];
    % Keep the original scheduled dispatch vector and interpolation intact.
    % power_scale is in that dispatch input; only availability is gated here.
    lookups=find_system(physics,'SearchDepth',1,'BlockType','Lookup_n-D');
    assert(numel(lookups)==1,'LatestV2:Lookup','Expected one physical lookup in %s',physics);
    lp=get_param(lookups{1},'PortHandles');
    multiplier=[physics '/DayAvailablePower'];
    add_block('simulink/Math Operations/Product',multiplier,'Inputs','**','Position',[420 550 460 600]);
    mp=get_param(multiplier,'PortHandles');
    line=get_param(lp.Outport(1),'Line');
    destinations=get_param(line,'DstPortHandle');
    assert(all(destinations~=-1),'LatestV2:PowerLine','Unexpected open power connection.');
    delete_line(line);
    add_line(physics,lp.Outport(1),mp.Inport(1),'autorouting','on');
    for dest=reshape(destinations,1,[])
        add_line(physics,mp.Outport(1),dest,'autorouting','on');
    end
    local=get_param([physics '/Enabled Clock'],'PortHandles');
    gate=hourly(physics,['DayGate_' p.id],['DayGate_' p.id],local.Outport(1),[150 550 310 590]);
    add_line(physics,gate,mp.Inport(2),'autorouting','on');
    addTap(physics,gate,['DayAvailability_' p.id],60,[500 550 680 580]);
    addTap(physics,mp.Outport(1),['DayTargetPower_' p.id],60,[500 610 680 640]);

    % Reuse BOTH of v2's existing physical terminal isolation switches.
    enable=get_param([agent '/Agent_Access_Enable'],'PortHandles');
    oldLine=get_param(enable.Outport(1),'Line');
    dests=get_param(oldLine,'DstPortHandle');
    assert(numel(dests)==2,'LatestV2:SwitchWiring','Expected two existing switch controls.');
    for dest=reshape(dests,1,[])
        parent=get_param(get_param(dest,'Parent'),'Name');
        assert(startsWith(parent,'Access_Control_PS_Conn'),'LatestV2:SwitchWiring','Unexpected access destination.');
    end
    closed=hourly(agent,['DayClosed_' p.id],['DayClosed_' p.id], ...
        addLocalDayClock(agent),[450 400 620 440]);
    product=[agent '/DayElectricalAccess'];
    add_block('simulink/Math Operations/Product',product,'Inputs','**','Position',[650 400 690 440]);
    ports=get_param(product,'PortHandles'); delete_line(oldLine);
    add_line(agent,enable.Outport(1),ports.Inport(1),'autorouting','on');
    add_line(agent,closed,ports.Inport(2),'autorouting','on');
    for dest=reshape(dests,1,[]), add_line(agent,ports.Outport(1),dest,'autorouting','on'); end
    addTap(agent,ports.Outport(1),['DaySwitch_' p.id],60,[730 400 900 430]);
    manifest.controlled_existing_switches=manifest.controlled_existing_switches+2;
    prefix=regexprep(p.agent,'Agent','');
    addElectricalTaps(mdl,p.id,prefix,320+90*k);
    write(fullfile(outputDir,'build_progress.json'),struct('stage','components','completed',k,'total',6));
end
% Record every existing node's signed physical power. These extra taps only
% observe the delivered Scopes products; they do not alter dispatch or wiring.
manifest.all_power_nodes={'PV1','Hospital','Gen1','WT1','CommCenter','DESD1', ...
    'DESD2','Gen2','ResArea1','DESD3','PV2','DESD4','ResArea2'};
scopes=[mdl '/Scopes'];
extra={'Gen1','WT1','DESD1','DESD2','Gen2','DESD3','DESD4'};
for k=1:numel(extra)
    name=extra{k};
    ports=get_param([scopes '/Power_' name],'PortHandles');
    assert(numel(ports.Outport)==1,'LatestV2:PowerTap','Missing physical power output for %s',name);
    addTap(scopes,ports.Outport(1),['DayPowerW_' name],60,[1900 2100+50*k 2100 2130+50*k]);
end
for k=1:4
    ports=get_param([scopes '/SOC Monitor DESD' num2str(k)],'PortHandles');
    addTap(scopes,ports.Outport(1),['DaySOCPercent_DESD' num2str(k)],60,[2550 2350+50*k 2780 2380+50*k]);
    ports=get_param([scopes '/VScopeFrom_DESD' num2str(k)],'PortHandles');
    addTap(scopes,ports.Outport(1),['DayVoltageV_DESD' num2str(k)],60,[2850 2350+50*k 3080 2380+50*k]);
end
manifest.mapping_profile='report16_v1';
if strcmp(cfg.storage_initialization.contract,'rated_soc_floor10_v3')
    for k=1:4
        addStoragePowerGuard(mdl,k);
    end
end
if any(strcmp(cfg.storage_initialization.contract,{'rated_soc_floor10_v3','rated_soc_terminal50_v2','multiday_arrival_soc'}))
    % Observe the deployed optimizer without changing its update equations.
    for k=1:4
        parent=[mdl '/DESDAgent' num2str(k) '/Intelligence'];
        ports=get_param([parent '/Chart'],'PortHandles');
        addTap(parent,ports.Outport(3),['DayDispatch_DESD' num2str(k)],60,[1500 900 1700 940]);
        set_param([parent '/DayDispatch_DESD' num2str(k) '_Log'],'MaxDataPoints','1');
    end
    parent=[mdl '/Scopes/SOC Monitor DESD1'];
    ports=get_param([parent '/ScheduleStatus'],'PortHandles');
    addTap(parent,ports.Outport(1),'DayScheduleStatus',60,[1200 900 1400 940]);
    set_param([parent '/DayScheduleStatus_Log'],'MaxDataPoints','1');
    manifest.algorithm_profile=cfg.storage_initialization.contract;
end
write(fullfile(outputDir,'build_progress.json'),struct('stage','native_compile'));
set_param(mdl,'SimulationCommand','update');
manifest.native_update_passed=true;
save_system(mdl);
write(fullfile(outputDir,'model_build.json'),manifest);
write(fullfile(outputDir,'build_progress.json'),struct('stage','compiled'));
end

function addStoragePowerGuard(mdl,k)
% Feed measured, integrated Wh back to the power request before P/V.
monitor=sprintf('%s/Scopes/SOC Monitor DESD%d',mdl,k);
energy=[monitor '/EnergyWh'];
set_param(energy,'LimitOutput','off'); % expose any actual energy overshoot
tag=sprintf('DayEnergyWh_DESD%d',k);
add_block('simulink/Signal Routing/Goto',[monitor '/EnergyFeedback'], ...
    'GotoTag',tag,'TagVisibility','global','Position',[840 240 970 270]);
add_line(monitor,'EnergyWh/1','EnergyFeedback/1','autorouting','on');
control=sprintf('%s/DESDAgent%d/Control Layer',mdl,k);
add_block('simulink/Signal Routing/From',[control '/StoredWh'],'GotoTag',tag, ...
    'Position',[100 220 220 245]);
lookup=find_system(control,'SearchDepth',1,'BlockType','Lookup_n-D');
divider=find_system(control,'SearchDepth',1,'BlockType','Product','Inputs','*/');
assert(isscalar(lookup) && isscalar(divider),'SOC:Guard','Unexpected storage power path.');
req=get_param(lookup{1},'PortHandles'); div=get_param(divider{1},'PortHandles');
% The native electrical solver updates once per minute. Allow two updates
% of headroom for the current-source delay close to either energy limit.
guard=[control '/EnergyLimitedPower'];
add_block('simulink/User-Defined Functions/MATLAB Function',guard,'Position',[380 205 535 265]);
sf=sfroot;
chart=sf.find('-isa','Stateflow.EMChart','Path',guard);
chart.Script=sprintf(['function allowed = limit(request,energy)\n' ...
    'allowed = storage_allowed_power(request,energy,E_min(%d),E_max(%d),P_DESD_min(%d),P_DESD_max(%d));\nend\n'],k,k,k,k);
for param={'E_min','E_max','P_DESD_min','P_DESD_max'}
    d=Stateflow.Data(chart); d.Name=param{1}; d.Scope='Parameter';
    d.Props.Array.Size='[1 4]';
end
gp=get_param(guard,'PortHandles');
delete_line(control,req.Outport(1),div.Inport(1));
add_line(control,req.Outport(1),gp.Inport(1),'autorouting','on');
add_line(control,'StoredWh/1','EnergyLimitedPower/2','autorouting','on');
add_line(control,gp.Outport(1),div.Inport(1),'autorouting','on');
addTap(control,gp.Outport(1),sprintf('DayAllowedPower_DESD%d',k),60,[560 260 720 290]);
end

function out=addLocalDayClock(parent)
mdl=bdroot(parent);
path=[parent '/DayClock'];
add_block([mdl '/PVAgent1/Physics/Enabled Clock'],path,'Position',[360 400 410 440]);
p=get_param(path,'PortHandles'); out=p.Outport(1);
end

function out=hourly(parent,name,value,clock,position)
path=[parent '/' name];
add_block('simulink/Lookup Tables/1-D Lookup Table',path,'Table',value, ...
    'BreakpointsForDimension1','0:3600:82800','InterpMethod','Flat', ...
    'ExtrapMethod','Clip','Position',position);
p=get_param(path,'PortHandles'); add_line(parent,clock,p.Inport(1),'autorouting','on'); out=p.Outport(1);
end

function addTap(parent,source,name,sampleTime,position)
path=[parent '/' name '_Log'];
add_block('simulink/Sinks/To Workspace',path,'VariableName',name, ...
    'SaveFormat','Timeseries','MaxDataPoints','20000','SampleTime',num2str(sampleTime),'Position',position);
p=get_param(path,'PortHandles'); add_line(parent,source,p.Inport(1),'autorouting','on');
end

function addElectricalTaps(mdl,id,prefix,y)
v=[mdl '/DayVoltage_' id]; i=[mdl '/DayCurrent_' id]; product=[mdl '/DayPower_' id];
add_block('simulink/Signal Routing/From',v,'GotoTag',['V_' prefix],'Position',[40 y 120 y+20]);
add_block('simulink/Signal Routing/From',i,'GotoTag',['I_' prefix],'Position',[40 y+25 120 y+45]);
add_block('simulink/Math Operations/Product',product,'Inputs','**','Position',[170 y 210 y+45]);
vp=get_param(v,'PortHandles'); ip=get_param(i,'PortHandles'); pp=get_param(product,'PortHandles');
add_line(mdl,vp.Outport(1),pp.Inport(1)); add_line(mdl,ip.Outport(1),pp.Inport(2));
addTap(mdl,vp.Outport(1),['DayVoltageV_' id],60,[280 y 430 y+20]);
addTap(mdl,ip.Outport(1),['DayCurrentA_' id],60,[470 y 620 y+20]);
addTap(mdl,pp.Outport(1),['DayPowerW_' id],60,[660 y 810 y+20]);
end

function write(path,value)
fid=fopen(path,'w','n','UTF-8'); assert(fid>=0,'LatestV2:Output','Cannot write manifest.');
cleanup=onCleanup(@() fclose(fid)); fprintf(fid,'%s',jsonencode(value,'PrettyPrint',true));
end
