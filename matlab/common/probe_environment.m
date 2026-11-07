function probe_environment(outputFile, sourceModel)
% Read-only environment/model probe. Does not save or modify sourceModel.
report = struct('matlab_version', version, 'release', version('-release'), ...
    'matlabroot', matlabroot, 'products', ver, 'model_loaded', false);
report.requirements=check_day_requirements(false);
try
    report.model_load_attempted=~isempty(sourceModel);
    if ~isempty(sourceModel)
        load_system(sourceModel);
        [~, mdl] = fileparts(sourceModel);
        report.model_loaded = true;
        report.model_version = get_param(mdl, 'LastSavedArchitecture');
        close_system(mdl, 0);
    end
catch ex
    report.error_id = ex.identifier;
    report.error = getReport(ex, 'extended', 'hyperlinks', 'off');
end
fid = fopen(outputFile, 'w', 'n', 'UTF-8');
cleanup = onCleanup(@() fclose(fid));
fprintf(fid, '%s', jsonencode(report, 'PrettyPrint', true));
end
