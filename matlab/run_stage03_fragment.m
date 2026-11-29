function run_stage03_fragment(folder)
% Compare hospital isolation, grid loss and reclosure on a private reference copy.
root=fileparts(fileparts(mfilename('fullpath')));
reference=fullfile(root,'matlab','multiday_reference');
mdl='simulator_uncertainty';
assert(~isfolder(folder) && ~bdIsLoaded(mdl));
mkdir(folder);
for item={[mdl '.slx'],'*.m','compiled.json'}
    copyfile(fullfile(reference,item{1}),folder);
end
copyfile(fullfile(reference,'Output'),fullfile(folder,'Output'));
copyfile(fullfile(root,'simulink','Resources'),fullfile(folder,'Resources'));
previous=pwd;
cleanup=onCleanup(@() restore(mdl,previous));
cd(folder); load_system(fullfile(folder,[mdl '.slx']));
ws=get_param(mdl,'ModelWorkspace');
assignin(ws,'DayJobConfiguration',struct('compiled_file',fullfile(folder,'compiled.json'), ...
    'output_dir',folder,'forecast_file',fullfile(folder,'Output','forecasted_data_1h.mat')));
edges='[0 600 1200 1800 2400 3000]';
agent=[mdl '/LoadAgent2'];
for b={[agent '/DayClosed_Hospital'],[agent '/Physics/DayGate_Hospital']}
    set_param(b{1},'Table','[1 0 1 1 1 1]','BreakpointsForDimension1',edges);
end
add_stage03_tie(mdl,[1 1 1 0 1 1],edges);
set_param([mdl '/DayEnd'],'Value','3000');
save_system(mdl);
out=sim(Simulink.SimulationInput(mdl).setModelParameter('CaptureErrors','on'));
save('fragment.mat','out','-v7.3');
r=struct('error',out.ErrorMessage,'windows_s',[0 600 1200 1800 2400 3000], ...
 'hospital_command',[1 0 1 1 1 1],'grid_command',[1 1 1 0 1 1], ...
 'scope','Reference dispatch; isolated grid-loss experiment, not template dispatch');
if ismember('DayTime',out.who)
    day=out.DayTime; [~,start]=max(day.Data(:)>0);
    epoch=day.Time(start)-day.Data(start);
    r.end_seconds=day.Data(end);
    names={'GridCurrent','DayPowerW_Hospital','DayCurrentA_Hospital','DayVoltageV_Hospital','DaySwitch_Hospital'};
    for k=1:numel(names)
        ts=out.get(names{k}); t=ts.Time-epoch;
        for j=1:5
            keep=t>=600*j-240 & t<600*j;
            r.(names{k})(j)=mean(ts.Data(keep));
        end
    end
end
fid=fopen('fragment.json','w'); fprintf(fid,'%s',jsonencode(r,'PrettyPrint',true)); fclose(fid);
end
function restore(mdl,folder)
if bdIsLoaded(mdl), close_system(mdl,0);end
cd(folder);
end


