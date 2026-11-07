function text=inspect_latest_v2_run(outputDir)
saved=load(fullfile(outputDir,'simulation_output.mat'));
simOut=saved.simOut;
clock=simOut.get('DayTime');
values=double(clock.Data(:)); time=double(clock.Time(:));
report=struct('time_shape',size(clock.Time),'data_shape',size(clock.Data), ...
    'sample_count',numel(values),'positive_day_samples',nnz(values>0), ...
    'day_min',min(values),'day_max',max(values),'last_sim_time',time(end), ...
    'execution_info',evalc('disp(simOut.SimulationMetadata.ExecutionInfo)'), ...
    'timing_info',evalc('disp(simOut.SimulationMetadata.TimingInfo)'), ...
    'outputs',{simOut.who});
probe=simOut.get('DayCommProbe');
report.communication_data_shape=size(probe.Data);
report.communication_time_first=probe.IsTimeFirst;
matrix=day_signal_values(probe);
weights=reshape(saved.applied.W(1,2,:),1,24);
weightError=abs(matrix(:,1:24)-weights);
messageError=abs(matrix(:,49:72)-matrix(:,1:24).*matrix(:,25:48));
report.actual_comm_probe_samples=size(matrix,1);
report.actual_comm_weights_max_error=max(weightError(:));
report.actual_comm_contribution_max_error=max(messageError(:));
report.actual_comm_weights=matrix(end,1:24);
fid=fopen(fullfile(outputDir,'raw_run_inspection.json'),'w','n','UTF-8');
cleanup=onCleanup(@() fclose(fid));
fprintf(fid,'%s',jsonencode(report,'PrettyPrint',true));
text=jsonencode(report);
end
