function configure_stage03_horizon(mdl, agents, plans, gates)
% Called on a private built model. Inputs are applied hourly W plans in
% canonical agent order, and six named effective switch/gate vectors.
nHours=size(plans,2); duration=3600*nHours;
assert(size(plans,1)==13 && numel(unique(agents))==13 && mod(nHours,24)==0 && nHours>=24);
assert(all(isfinite(plans),'all'));
set_param([mdl '/DayEnd'],'Value',num2str(duration));
native=sprintf('%s/GenAgent1/Infrastructure/Enabled Clock/Enabled\nSubsystem/Constant1',mdl);
set_param(native,'Value',num2str(duration));
sf=sfroot;
for k=1:13
    agent=agents{k};
    if strcmp(agent,'GenAgent1')
        sub='Infrastructure';
    elseif startsWith(agent,'DESDAgent')
        sub='Control Layer';
    else
        sub='Physics';
    end
    parent=[mdl '/' agent '/' sub];
    lut=find_system(parent,'SearchDepth',1,'BlockType','Lookup_n-D','TableSource','Input port');
    assert(isscalar(lut),'Missing physical lookup in %s',parent);
    pc=get_param(lut{1},'PortConnectivity');
    set_param(pc(3).SrcBlock,'Value',sprintf('0:60:%d',duration-60));
    chart=sf.find('-isa','Stateflow.EMChart','Path',getfullname(pc(2).SrcBlock));
    assert(isscalar(chart));
    chart.Script=sprintf('function y=fcn(u)\ny=repelem(%s,60);\nend',mat2str(plans(k,:),17));
end
ids=fieldnames(gates);
assert(numel(ids)==6);
for k=1:numel(ids)
    id=ids{k}; g=gates.(id);
    for field={'closed','gate'}
        v=g.(field{1});
        assert(isvector(v) && numel(v)==nHours && all(ismember(v,[0,1])));
        if strcmp(field{1},'closed'), name=['/DayClosed_' id]; else, name=['/Physics/DayGate_' id]; end
        set_param([mdl '/' g.agent name],'BreakpointsForDimension1',sprintf('0:3600:%d',duration-3600), ...
            'Table',mat2str(reshape(double(v),1,[])));
    end
end
logs=find_system(mdl,'LookUnderMasks','all','BlockType','ToWorkspace');
for k=1:numel(logs)
    if ~startsWith(get_param(logs{k},'VariableName'),'DayDispatch_DESD')
        set_param(logs{k},'MaxDataPoints','inf');
    end
end
init=get_param(mdl,'InitFcn');
set_param(mdl,'InitFcn',sprintf(['%s\nUncertainty_Time=0:60:%d;\n' ...
    'PV_Error_Norm_Sim=repmat(PV_Error_Norm_Sim,1,%d);\n' ...
    'WT_Error_Norm_Sim=repmat(WT_Error_Norm_Sim,1,%d);\n' ...
    'Load_Error_Norm_Sim=repmat(Load_Error_Norm_Sim,1,%d);'],init,duration-60,repmat(nHours/24,1,3)));
end
