function text=compare_latest_v2_baseline(templateDir,compiledFile,outputDir)
% Compare a zero-event adapter run to the delivered v2 electrical model.
root=fileparts(fileparts(mfilename('fullpath')));
source=fullfile(root,'simulink');
adaptedDir=fullfile(outputDir,'adapted'); nativeDir=fullfile(outputDir,'native');
clone(templateDir,adaptedDir);
copyfile(compiledFile,fullfile(adaptedDir,'compiled.json'));
mdl='simulator_uncertainty';
if bdIsLoaded(mdl), close_system(mdl,0); end
cd(adaptedDir); load_system(fullfile(adaptedDir,[mdl '.slx']));
workspace=get_param(mdl,'ModelWorkspace');
assignin(workspace,'DayJobConfiguration',struct('compiled_file',fullfile(adaptedDir,'compiled.json'), ...
    'output_dir',adaptedDir,'forecast_file',fullfile(adaptedDir,'Output','forecasted_data_1h.mat')));
cfg=read_day_configuration(fullfile(adaptedDir,'compiled.json'));
set_param([mdl '/Microgrid_Configuration'],'AdjacencyConfig',mat2str(cfg.A(:,:,1)));
save_system(mdl); close_system(mdl,0);
manifest=jsondecode(fileread(fullfile(templateDir,'model_build.json')));
manifest.model=fullfile(adaptedDir,[mdl '.slx']);
write(fullfile(adaptedDir,'model_build.json'),manifest);
write(fullfile(outputDir,'baseline_progress.json'),struct('stage','adapted_no_events_running'));
run_latest_v2_day(fullfile(adaptedDir,'compiled.json'),adaptedDir,true);
saved=load(fullfile(adaptedDir,'simulation_output.mat'),'simOut');
adapterOut=saved.simOut;

clone(source,nativeDir);
cd(nativeDir); load_system(fullfile(nativeDir,[mdl '.slx']));
cleanup=onCleanup(@() close_system(mdl,0));
set_param(mdl,'ReturnWorkspaceOutputs','on');
write(fullfile(outputDir,'baseline_progress.json'),struct('stage','native_original_running'));
nativeOut=sim(Simulink.SimulationInput(mdl));
save(fullfile(nativeDir,'simulation_output.mat'),'nativeOut','-v7.3');
names=adapterOut.who;
checks=struct('name',{},'passed',{},'max_abs_error',{},'tolerance',{},'sample_count',{});
for k=1:numel(names)
    name=names{k};
    if ~(startsWith(name,'Power_') || startsWith(name,'IScopeFrom_') || ...
            startsWith(name,'VScopeFrom_') || startsWith(name,'SOCMonitor'))
        continue
    end
    actual=double(adapterOut.get(name)); reference=double(nativeOut.get(name));
    assert(isequal(size(actual),size(reference)),'LatestV2:BaselineShape','Different native sample shapes: %s',name);
    assert(all(isfinite(actual(:))) && all(isfinite(reference(:))),'LatestV2:BaselineFinite','Nonfinite output: %s',name);
    error=max(abs(actual(:)-reference(:))); tolerance=1e-3+1e-5*max(abs(reference(:)));
    checks(end+1)=struct('name',name,'passed',error<=tolerance,'max_abs_error',error, ...
        'tolerance',tolerance,'sample_count',numel(actual));
end
assert(numel(checks)>=30,'LatestV2:BaselineSignals','Too few common physical measurements.');
report=struct('status','passed','comparison','No-event adapted v2 versus original v2; identical bundled forecast', ...
    'absolute_tolerance',1e-3,'relative_tolerance',1e-5,'checks',checks, ...
    'adapted_model',manifest.model,'native_model',fullfile(nativeDir,[mdl '.slx']));
if ~all([checks.passed]), report.status='failed'; end
write(fullfile(outputDir,'baseline_comparison.json'),report);
assert(all([checks.passed]),'LatestV2:Baseline','Baseline comparison failed; see baseline_comparison.json.');
write(fullfile(outputDir,'baseline_progress.json'),struct('stage','completed'));
text=jsonencode(report);
end

function clone(source,destination)
assert(~isfolder(destination),'LatestV2:Exists','Refusing to overwrite a baseline model.');
mkdir(destination);
copyfile(fullfile(source,'simulator_uncertainty.slx'),destination);
copyfile(fullfile(source,'*.m'),destination);
copyfile(fullfile(source,'Resources'),fullfile(destination,'Resources'));
mkdir(fullfile(destination,'Output'));
copyfile(fullfile(source,'Output','forecasted_data_1h.mat'),fullfile(destination,'Output','forecasted_data_1h.mat'));
end

function write(path,value)
fid=fopen(path,'w','n','UTF-8'); assert(fid>=0); cleanup=onCleanup(@() fclose(fid));
fprintf(fid,'%s',jsonencode(value,'PrettyPrint',true));
end
