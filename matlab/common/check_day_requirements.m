function report = check_day_requirements(requirePhysical)
if nargin<1, requirePhysical=false; end
required={'MATLAB','Simulink','Stateflow','Simscape','Simscape Electrical'};
installed=ver;
names={installed.Name};
% Some R2026a distributions omit Stateflow from ver even though its native
% API and license are present. Test the actual required capability.
stateflowAvailable=false;
if exist('sfroot','file')~=0 && license('test','Stateflow')
    try
        sf=sfroot;
        % R2026a sfroot.m delegates to slroot (Simulink.Root).
        stateflowAvailable=isa(sf,'Simulink.Root');
    catch
        stateflowAvailable=false;
    end
end
if stateflowAvailable && ~ismember('Stateflow',names), names{end+1}='Stateflow'; end
missing=setdiff(required,names,'stable');
report=struct('release',version('-release'),'installed',{names},'missing',{missing}, ...
    'physical_model_available',isempty(missing),'stateflow_native_api',stateflowAvailable, ...
    'optimization_solver_available',exist('quadprog','file')~=0, ...
    'optimization_note','No direct Optimization Toolbox solver calls in delivered model; actual native compilation/run verifies dependencies.');
if requirePhysical && ~isempty(missing)
    error('Day:MissingProducts','Physical model requires these uninstalled products: %s.',strjoin(missing,', '));
end
end
