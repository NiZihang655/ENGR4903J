function check_hourly_probe(folder,report)
rows=[];
for d=1:5
    root=fullfile(folder,sprintf('D%d',d));
    sim=load(fullfile(root,'simulation_output.mat'),'out');
    applied=jsondecode(fileread(fullfile(root,'applied_configuration.json')));
    w=reshape(applied.W_flat,13,13,24);
    values=day_signal_values(sim.out.DayCommProbe);
    assert(size(values,2)==72 && size(values,1)>0);
    e1=max(abs(values(:,1:24)-reshape(w(1,2,:),1,24)),[],'all');
    e2=max(abs(values(:,49:72)-values(:,1:24).*values(:,25:48)),[],'all');
    assert(e1<1e-12 && e2<1e-9);
    rows=[rows;d,size(values,1),e1,e2,max(abs(values(:,49:72)),[],'all')];
end
disp(rows)
writetable(array2table(rows,'VariableNames',{'day','samples','max_weight_error','max_message_error','max_abs_output'}),report);
end
