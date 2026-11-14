function text = verify_latest_v2_parameters(compiledFile,outputDir)
% Native model parameter/initialization checks. Deliberately NOT a simulation.
mdl='simulator_uncertainty';
cfg=read_day_configuration(compiledFile);
root=fileparts(fileparts(mfilename('fullpath')));
source=getenv('ENGR4903_MODEL_SOURCE');
if isempty(source), source=fullfile(root,'simulink'); end
forecast=fullfile(source,'Output','forecasted_data_1h.mat');
if isfile(fullfile(outputDir,'forecast_input.mat'))
    forecast=fullfile(outputDir,'forecast_input.mat');
end
inputs=prepare_day_inputs(compiledFile,forecast);
config=[mdl '/Microgrid_Configuration'];
names=get_param(config,'MaskNames'); values=get_param(config,'MaskValues');
restore=onCleanup(@() restoreConfiguration(config,names,values));
checks=struct('name',{},'passed',{});
snapshots=cell(1,24);
for h=1:24
    for k=1:13, set_param(config,names{k},'on'); end
    set_param(config,'AdjacencyConfig',mat2str(cfg.A(:,:,h)));
    % Runs the v2 initialization that actually reads the Simulink mask.
    evalin('base','initAgents_f;');
    socReceipt=apply_initial_soc(cfg,mdl);
    actualA=evalin('base','A'); actualW=evalin('base','W');
    verify(isequal(actualA,cfg.A(:,:,h)),sprintf('native_mask_to_A_hour_%02d',h-1));
    delta=abs(actualW-cfg.W(:,:,h));
    verify(max(delta(:))<1e-12,sprintf('native_mask_to_W_hour_%02d',h-1));
    snapshots{h}=struct('hour',h-1,'adjacency_parameter',get_param(config,'AdjacencyConfig'), ...
        'A',actualA,'W',actualW,'active',evalin('base','ActiveAgentMask'),'storage_initialization',socReceipt);
end
% Use a known connected graph for the separate native checkbox smoke check.
set_param(config,'AdjacencyConfig',mat2str(ones(13)-eye(13)));
set_param(config,'Enable_PV1','off');
evalin('base','initAgents_f;');
active=evalin('base','ActiveAgentMask');
verify(active(1)==0,'native_PV1_checkbox_to_active_mask');
valueExpression=get_param([mdl '/PVAgent1/Agent_Access_Enable'],'Value');
verify(evalin('base',valueExpression)==0,'native_PV1_access_signal_parameter_zero');
verify(all(evalin('base','A(1,:)')==0),'native_offline_agent_removed_from_communication');
set_param(config,'Enable_PV1','on');
evalin('base','initAgents_f;');
verify(evalin('base',valueExpression)==1,'native_PV1_access_parameter_restored');

% Exercise the exact constant that fans out to both original isolation switches.
% A zero parameter proves receipt at that source block; current is unverified.
branch=[mdl '/PVAgent2/Agent_Access_Enable'];
originalValue=get_param(branch,'Value');
branchRestore=onCleanup(@() set_param(branch,'Value',originalValue));
set_param(branch,'Value','0');
verify(strcmp(get_param(branch,'Value'),'0'),'native_PV2_switch_driver_parameter_zero');
set_param(branch,'Value',originalValue);
verify(strcmp(get_param(branch,'Value'),originalValue),'native_PV2_switch_driver_parameter_restored');

% Check source-linked v2 forecasts, rather than the earlier model's forecasts.
for k=1:numel(cfg.components)
    p=cfg.components(k);
    original=inputs.forecast_original.(p.forecast_field)(p.forecast_row,:);
    actual=inputs.data.(p.forecast_field)(p.forecast_row,:);
    expected=original.*reshape(p.effective_scale,1,24);
    verify(max(abs(actual-expected))<1e-12,['v2_forecast_' p.id]);
    verify(isequal(inputs.(['DayClosed_' p.id]),reshape(double(p.closed),1,24)), ...
        ['v2_branch_schedule_' p.id]);
end
save(fullfile(outputDir,'v2_prepared_inputs.mat'),'inputs','snapshots','-v7');
write(fullfile(outputDir,'initial_soc_receipt.json'),socReceipt);
write(fullfile(outputDir,'native_parameter_snapshots.json'),struct('hours',{snapshots}));
report=struct('status','passed','kind','NATIVE_V2_PARAMETERS_AND_INITIALIZATION', ...
    'physical_simulation_executed',false,'timed_events_executed',false, ...
    'scenario_sha256',cfg.scenario_sha256,'checks',checks, ...
    'storage_initialization',socReceipt, ...
    'forecast_file',forecast,'forecast_note','Inputs checked against the selected task forecast', ...
    'limitations',{{'24 snapshots are separate parameter/initialization checks, not a running 24-hour simulation', ...
    'Original access checkbox couples electrical and communication offline states; independent timed controls still require a model adapter', ...
    'Actual switch currents and per-hour CommAdapter execution remain unverified'}});
write(fullfile(outputDir,'parameter_checks.json'),report);
text=jsonencode(report);

    function verify(passed,name)
        checks(end+1)=struct('name',name,'passed',logical(passed));
        assert(passed,'LatestV2:Check','Failed: %s',name);
    end
end

function restoreConfiguration(block,names,values)
for k=1:numel(names), set_param(block,names{k},values{k}); end
evalin('base','initAgents_f;');
end

function write(path,value)
fid=fopen(path,'w','n','UTF-8'); assert(fid>=0,'LatestV2:Output','Cannot write evidence.');
cleanup=onCleanup(@() fclose(fid)); fprintf(fid,'%s',jsonencode(value,'PrettyPrint',true));
end
