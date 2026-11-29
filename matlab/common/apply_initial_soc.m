function receipt=apply_initial_soc(cfg,mdl)
% Called AFTER initAgents_f, before native update/sim initialization.
s=cfg.storage_initialization;
lo=reshape(evalin('base','E_min'),1,4);hi=reshape(evalin('base','E_max'),1,4);
arrival=strcmp(s.contract,'multiday_arrival_soc');
rated=arrival || any(strcmp(s.contract,{'rated_soc_floor10_v3','rated_soc_terminal50_v2'}));
assert(rated || strcmp(s.contract,'initial_soc_v1'),'SOC:Contract','Unknown SOC input contract.');
assert(isequal(s.order(:),{'DESD1';'DESD2';'DESD3';'DESD4'}),'SOC:Order','Unexpected storage IDs.');
assert(max(abs(lo-reshape(s.E_min_Wh,1,4)))<1e-9 && max(abs(hi-reshape(s.E_max_Wh,1,4)))<1e-9, ...
    'SOC:Capacity','Compiled capacities disagree with actual model defaults.');
target=reshape(s.E_init_Wh,1,4);
if rated
    cap=reshape(evalin('base','E_capacity'),1,4);
    assert(max(abs(cap-reshape(s.E_capacity_Wh,1,4)))<1e-9,'SOC:Capacity','Rated capacity mismatch.');
    expected=reshape(s.soc_percent,1,4)/100.*cap;
    terminal=reshape(evalin('base','E_target'),1,4);
    assert(max(abs(terminal-reshape(s.E_target_Wh,1,4)))<1e-9 && ...
        (all(s.soc_percent==50) || (arrival && all(s.soc_percent>=10 & s.soc_percent<=80))),'SOC:Target','Expected fixed 50 percent start and end.');
else
    expected=lo+reshape(s.soc_percent,1,4)/100.*(hi-lo);
end
assert(all(isfinite(target)) && max(abs(target-expected))<1e-9,'SOC:Conversion','SOC/Wh disagreement.');
before=reshape(evalin('base','E_init'),1,4);
if strcmp(s.source,'legacy_model_default')
    assert(max(abs(before-target))<1e-9,'SOC:Legacy','Default E_init differs from compiler contract.');
end
assignin('base','E_init',target);
receipt=s;receipt.actual_E_init_Wh=reshape(evalin('base','E_init'),1,4);
receipt.before_override_E_init_Wh=before;
receipt.actual_E_min_Wh=lo;receipt.actual_E_max_Wh=hi;
receipt.seed=evalin('base','Uncertainty_Seed');
receipt.integrators=struct('id',{},'path',{},'expression',{},'resolved_Wh',{});
receipt.schedulers=struct('id',{},'path',{},'parameter_scope',{},'resolved_Wh',{});
sf=sfroot;
for k=1:4
    id=['DESD' num2str(k)];
    blocks=find_system([mdl '/Scopes/SOC Monitor ' id],'LookUnderMasks','all','Name','EnergyWh');
    assert(numel(blocks)==1,'SOC:Integrator','Missing EnergyWh for %s',id);
    expression=get_param(blocks{1},'InitialCondition');actual=evalin('base',expression);
    assert(strcmp(expression,sprintf('E_init(%d)',k)) && abs(actual-target(k))<1e-9,'SOC:Integrator','Wrong integrator initial energy.');
    receipt.integrators(k)=struct('id',id,'path',blocks{1},'expression',expression,'resolved_Wh',actual);
    charts=sf.find('-isa','Stateflow.Chart');found=[];
    for q=1:numel(charts)
        if startsWith(charts(q).Path,[mdl '/DESDAgent' num2str(k) '/'])
            data=charts(q).find('-isa','Stateflow.Data','Name','E_init');
            if ~isempty(data),found=charts(q);break;end
        end
    end
    assert(~isempty(found),'SOC:Scheduler','Missing DESD E_init scheduler parameter.');
    data=found.find('-isa','Stateflow.Data','Name','E_init');
    assert(strcmp(data.Scope,'Parameter'),'SOC:Scheduler','E_init must be a scheduler Parameter.');
    resolved=slResolve('E_init',found.Path);
    assert(max(abs(reshape(resolved,1,4)-target))<1e-9,'SOC:Scheduler','Scheduler resolves a different E_init.');
    receipt.schedulers(k)=struct('id',id,'path',found.Path,'parameter_scope',data.Scope,'resolved_Wh',resolved(k));
end
end
