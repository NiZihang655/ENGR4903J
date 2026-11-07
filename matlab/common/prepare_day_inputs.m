function inputs = prepare_day_inputs(compiledFile, forecastFile)
% Pure MATLAB application of a complete day; no Stateflow/Simscape required.
cfg = read_day_configuration(compiledFile);
original = load(forecastFile);
data = original;
inputs = struct('configuration',cfg,'forecast_original',original);
for k=1:numel(cfg.components)
    p=cfg.components(k);
    assert(isfield(original,p.forecast_field), 'Day:Forecast','Missing %s.',p.forecast_field);
    matrix=original.(p.forecast_field);
    assert(size(matrix,1)>=p.forecast_row && size(matrix,2)==24, ...
        'Day:Forecast','Unexpected forecast dimensions for %s.',p.id);
    source=matrix(p.forecast_row,:);
    assert(all(isfinite(source)), 'Day:Forecast','Nonfinite forecast for %s.',p.id);
    data.(p.forecast_field)(p.forecast_row,:)=source.*reshape(p.effective_scale,1,24);
    inputs.(['DayBase_' p.id])=repelem(source,60);
    inputs.(['DayScale_' p.id])=reshape(double(p.effective_scale),1,24);
    inputs.(['DayClosed_' p.id])=reshape(double(p.closed),1,24);
end
inputs.data=data;
inputs.W=cfg.W;
inputs.A=cfg.A(:,:,1);
end
