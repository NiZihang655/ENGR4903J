function forecast_editor_data(action, sourceFile, targetFile, baselineFile)
% Convert the project forecast to and from a Signal Editor dataset.
% New editor datasets use hours; previously created second-based files remain valid.
names = {'PV1','PV2','WT1','ResArea1','Hospital','ResArea2','CommCenter'};
fields = {'PV_profile','PV_profile','WT_profile','Load_profile','Load_profile','Load_profile','Load_profile'};
rows = [1 2 1 1 2 3 4];
switch action
    case 'export'
        data = load(sourceFile);
        scenario = Simulink.SimulationData.Dataset;
        for k = 1:numel(names)
            values = data.(fields{k})(rows(k),:);
            assert(numel(values) == 24 && all(isfinite(values)), 'ForecastEditor:Data', ...
                'Invalid 24-hour forecast for %s.', names{k});
            signal = timeseries([values(:); values(end)], (0:24)');
            signal.TimeInfo.Units = 'hours';
            signal.Name = names{k};
            signal = setinterpmethod(signal, 'zoh');
            scenario = scenario.addElement(signal, names{k});
        end
        save(targetFile, 'scenario');
    case 'import'
        edited = load(sourceFile, 'scenario');
        assert(isfield(edited,'scenario') && isa(edited.scenario,'Simulink.SimulationData.Dataset'), ...
            'ForecastEditor:Dataset', 'The edited file must contain the scenario dataset.');
        data = load(baselineFile);
        for k = 1:numel(names)
            element = edited.scenario.getElement(names{k});
            if isa(element,'Simulink.SimulationData.Signal')
                signal = element.Values;
            else
                signal = element;
            end
            assert(isa(signal,'timeseries'), 'ForecastEditor:Signal', '%s must be a timeseries.', names{k});
            times = signal.Time(:);
            values = signal.Data(:);
            if strcmp(signal.TimeInfo.Units, 'hours')
                times = times * 3600;
            end
            assert(numel(times) >= 2 && numel(times) == numel(values) && ...
                all(isfinite(times)) && all(diff(times) > 0) && times(1) <= 0 && times(end) >= 23*3600, ...
                'ForecastEditor:Time', '%s must have increasing times covering 00:00 to 23:00.', names{k});
            assert(isreal(values) && all(isfinite(values)) && all(values >= 0), 'ForecastEditor:Value', ...
                '%s must contain finite nonnegative values.', names{k});
            data.(fields{k})(rows(k),:) = interp1(times, values, (0:23)' * 3600, 'previous')';
        end
        save(targetFile, '-struct', 'data');
    otherwise
        error('ForecastEditor:Action', 'Unknown action: %s', action);
end
end
