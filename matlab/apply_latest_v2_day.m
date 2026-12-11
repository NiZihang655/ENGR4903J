function apply_latest_v2_day(mdl)
% InitFcn runs this AFTER v2 initAgents_f, which clears the base workspace.
workspace=get_param(mdl,'ModelWorkspace');
job=getVariable(workspace,'DayJobConfiguration');
inputs=prepare_day_inputs(job.compiled_file,job.forecast_file);
cfg=inputs.configuration;
socReceipt=apply_initial_soc(cfg,mdl);
assignin('base','data',inputs.data);
if isfield(cfg,'hourly_active')
    % Keep the static registration graph separate from the message weights.
    assignin('base','W',cfg.W);
elseif ~isfield(cfg,'consensus_active')
assignin('base','W',cfg.W);
assignin('base','A',cfg.A(:,:,1));
else
    cfg.A=repmat(evalin('base','A'),1,1,24);
    cfg.W=repmat(evalin('base','W'),1,1,24);
    cfg.A_flat=cfg.A(:); cfg.W_flat=cfg.W(:);
end
for k=1:numel(cfg.components)
    p=cfg.components(k);
    % Dispatch already includes power_scale. This separate binary gate makes
    % an outage exact without applying a power reduction a second time.
    assignin('base',['DayGate_' p.id],reshape(double(p.enabled).*double(p.closed),1,24));
    assignin('base',['DayClosed_' p.id],reshape(double(p.closed),1,24));
end
registry=evalin('base','agent_registry');
for k=1:numel(registry)
    registry(k).neighbor_indices=find(any(cfg.A(registry(k).index,:,:)~=0,3));
end
assignin('base','agent_registry',registry);
assignin('base','DayScenarioApplied',cfg);
snapshot=struct('scenario_sha256',cfg.scenario_sha256,'components',cfg.components, ...
    'storage_initialization',socReceipt, ...
    'agent_order',{cfg.agent_order},'A_flat',cfg.A_flat,'W_flat',cfg.W_flat, ...
    'forecast_file',job.forecast_file,'forecast_before',inputs.forecast_original, ...
    'forecast_applied',inputs.data);
fid=fopen(fullfile(job.output_dir,'applied_configuration.json'),'w','n','UTF-8');
assert(fid>=0,'LatestV2:Output','Cannot write applied inputs.');
cleanup=onCleanup(@() fclose(fid));
fprintf(fid,'%s',jsonencode(snapshot,'PrettyPrint',true));
fid2=fopen(fullfile(job.output_dir,'initial_soc_receipt.json'),'w','n','UTF-8');
assert(fid2>=0,'SOC:Receipt','Cannot write SOC receipt.');
fprintf(fid2,'%s',jsonencode(socReceipt,'PrettyPrint',true));fclose(fid2);
end
