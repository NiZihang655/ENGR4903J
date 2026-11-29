function run_stage03_template(job,folder)
% Run frozen hourly inputs on one continuous privately built electrical network.
root=fileparts(fileparts(mfilename('fullpath')));
reference=fullfile(root,'matlab','multiday_reference');
mdl='simulator_uncertainty';
assert(~isfolder(folder),'Multiday output directory already exists.');
if bdIsLoaded(mdl)
    % Single-day prepare can leave its clean model in this service Engine.
    serviceModel=fullfile(getenv('ENGR4903_MODEL_SOURCE'),[mdl '.slx']);
    assert((strcmp(get_param(mdl,'Dirty'),'off') || strcmpi(get_param(mdl,'FileName'),serviceModel)) && strcmp(get_param(mdl,'SimulationStatus'),'stopped'), ...
        'Cannot switch away from an edited or running model.');
    close_system(mdl,0);
end
mkdir(folder);
copyfile(job,fullfile(folder,'frozen_input'));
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
cfg=jsondecode(fileread('compiled.json'));
[plans,gates,tie,access,initialWh]=stage03_template_inputs(job,cfg);
cfg.storage_initialization.contract='multiday_arrival_soc';
cfg.storage_initialization.source='frozen_arrival_events';
cfg.storage_initialization.E_init_Wh=initialWh;
cfg.storage_initialization.soc_percent=100*initialWh./reshape(cfg.storage_initialization.E_capacity_Wh,1,4);
fid=fopen('compiled.json','w','n','UTF-8');
fprintf(fid,'%s',jsonencode(cfg)); fclose(fid);
copyfile(fullfile(root,'matlab','common','apply_initial_soc.m'),folder,'f');
save('reserve_input.mat','plans','initialWh');
[rc,msg]=system(sprintf('py -3.11 "%s" "%s" "%s"',fullfile(root,'tools','stage03_reserve.py'),job,folder));
assert(rc==0,'Reserve dispatch failed: %s',msg);
schedule=load('reserve_schedule.mat');
plans([6 7 10 12],:)=schedule.storage;
demand=sum(plans([2 5 9 13],:),1)-sum(plans([1 4 6 7 10 11 12],:),1);
plans(8,:)=min(6000,max(0,0.65*demand)).*access.GenAgent2;
plans(3,:)=min(4000,max(0,demand-plans(8,:))).*access.GenAgent1;
island=~tie & access.GenAgent1;
plans(3,island)=0; % The physical regulator supplies Gen1 current in island mode.
save('applied_hours.mat','island','plans','gates','tie','access','job');
configure_stage03_horizon(mdl,cfg.agent_order,plans,gates);
edges=sprintf('0:3600:%d',(numel(tie)-1)*3600);
add_stage03_tie(mdl,tie,edges);
add_stage03_regulator(mdl,root,island,edges);
for name=fieldnames(access)'
    agent=[mdl '/' name{1}];
    add_block([mdl '/DayClock'],[agent '/EventClock']);
    add_block([mdl '/TieCommand'],[agent '/EventClosed'],'Table',mat2str(double(access.(name{1}))));
    add_line(agent,'EventClock/1','EventClosed/1');
    en=get_param([agent '/Agent_Access_Enable'],'PortHandles');
    line=get_param(en.Outport(1),'Line'); dest=get_param(line,'DstPortHandle');
    assert(numel(dest)==2);
    delete_line(line);
    add_block('simulink/Math Operations/Product',[agent '/EffectiveAccess'],'Inputs','**');
    add_line(agent,'Agent_Access_Enable/1','EffectiveAccess/1');
    add_line(agent,'EventClosed/1','EffectiveAccess/2');
    prod=get_param([agent '/EffectiveAccess'],'PortHandles');
    tap=[agent '/SwitchFeedback']; add_block([mdl '/DayTime_Log'],tap,'VariableName',['DaySwitch_' strrep(name{1},'Agent','')],'SampleTime','60');
    add_line(agent,'EffectiveAccess/1','SwitchFeedback/1');
    for port=dest(:)', add_line(agent,prod.Outport(1),port);end
end
save_system(mdl);
out=sim(Simulink.SimulationInput(mdl).setModelParameter('CaptureErrors','on'));
save('simulation_output.mat','out','-v7.3');
export_stage03_template(out,job);
end
function restore(mdl,folder)
if bdIsLoaded(mdl), close_system(mdl,0);end
cd(folder);
end






