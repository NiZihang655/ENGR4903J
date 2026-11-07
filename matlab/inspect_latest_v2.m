function text = inspect_latest_v2()
% Read the latest native model through supported Simulink APIs.
mdl='simulator_uncertainty';
report=struct('model',get_param(mdl,'FileName'), ...
    'InitFcn',get_param(mdl,'InitFcn'),'StopTime',get_param(mdl,'StopTime'), ...
    'Solver',get_param(mdl,'Solver'),'FixedStep',get_param(mdl,'FixedStep'));
blocks=find_system(mdl,'LookUnderMasks','all','FollowLinks','off','Type','Block');
report.switches={}; report.lookups={}; report.access_constants={};
for k=1:numel(blocks)
    path=blocks{k};
    reference=get_param(path,'ReferenceBlock');
    if contains(reference,'/Switch') || contains(get_param(path,'Name'),'Bus_Isolation_Switch_')
        report.switches{end+1}=struct('path',path,'reference',reference, ...
            'ports',get_param(path,'PortConnectivity'));
    end
    if strcmp(get_param(path,'BlockType'),'Lookup_n-D')
        report.lookups{end+1}=struct('path',path,'table',get_param(path,'Table'));
    end
    if strcmp(get_param(path,'BlockType'),'Constant') && ...
            contains(get_param(path,'Value'),'ActiveAgentMask')
        report.access_constants{end+1}=struct('path',path,'value',get_param(path,'Value'));
    end
end
config=[mdl '/Microgrid_Configuration'];
report.mask=struct('names',{get_param(config,'MaskNames')},'values',{get_param(config,'MaskValues')});
text=jsonencode(report);
end
