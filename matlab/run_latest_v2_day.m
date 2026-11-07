function text=run_latest_v2_day(compiledFile,outputDir,reuseExisting)
% Execute and verify the actual latest v2 electrical model for an effective day.
cleanup=onCleanup(@() closeModel);
try
    cfg=read_day_configuration(compiledFile);
    if nargin>=3 && reuseExisting
        manifest=jsondecode(fileread(fullfile(outputDir,'model_build.json')));
        mdl='simulator_uncertainty';
        if bdIsLoaded(mdl), close_system(mdl,0); end
        cd(outputDir);
        load_system(fullfile(outputDir,[mdl '.slx']));
        set_param(mdl,'StopTime','inf');
        save_system(mdl);
    else
        [mdl,manifest]=build_latest_v2_day(compiledFile,outputDir);
    end
    write(fullfile(outputDir,'run_progress.json'),struct('stage','simulating','started',datestr(now,30)));
    fprintf('LATEST_V2_SIMULATION_STARTED %s\n',datestr(now,30));
    simOut=sim(Simulink.SimulationInput(mdl));
    write(fullfile(outputDir,'run_progress.json'),struct('stage','verifying_outputs'));
    fprintf('LATEST_V2_SIMULATION_STOPPED %s\n',datestr(now,30));
    applied=evalin('base','DayScenarioApplied');
    save(fullfile(outputDir,'simulation_output.mat'),'simOut','applied','manifest','-v7.3');
    text=verify_saved_latest_v2_run(outputDir);
    plot_latest_v2_day(outputDir);

catch ex
    write(fullfile(outputDir,'run_result.json'),struct('status','failed','simulation_completed',false, ...
        'error_id',ex.identifier,'error',getReport(ex,'extended','hyperlinks','off')));
    rethrow(ex);
end

end

function closeModel
if bdIsLoaded('simulator_uncertainty'), close_system('simulator_uncertainty',0); end
end

function write(path,value)
fid=fopen(path,'w','n','UTF-8'); assert(fid>=0,'LatestV2:Output','Cannot write result.');
cleanup=onCleanup(@() fclose(fid)); fprintf(fid,'%s',jsonencode(value,'PrettyPrint',true));
end
