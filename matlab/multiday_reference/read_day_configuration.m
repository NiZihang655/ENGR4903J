function cfg = read_day_configuration(compiledFile)
% Read the compiler's explicit column-major wire format; reject bad matrices.
cfg = jsondecode(fileread(compiledFile));
assert(isfield(cfg,'storage_initialization'),'SOC:Contract','Missing compiled storage initialization.');
assert(cfg.schema_version == 1 && cfg.horizon_hours == 24, 'Day:Schema', 'Expected schema 1, 24 hours.');
assert(numel(cfg.components) == 6, 'Day:Components', 'Expected six PV/load components.');
assert(numel(cfg.A_flat) == 13*13*24 && numel(cfg.W_flat) == 13*13*24, ...
    'Day:MatrixSize', 'Expected 24 matrices of size 13 by 13.');
cfg.A = reshape(double(cfg.A_flat), 13, 13, 24);
cfg.W = reshape(double(cfg.W_flat), 13, 13, 24);
for h = 1:24
    a = cfg.A(:,:,h); w = cfg.W(:,:,h);
    assert(all(isfinite(a(:))) && all(a(:)==0 | a(:)==1) && isequal(a,a.') && all(diag(a)==0), ...
        'Day:Adjacency', 'Invalid adjacency at hour %d.', h-1);
    assert(max(conncomp(graph(a))) == 1, 'Day:Disconnected', 'Disconnected graph at hour %d.', h-1);
    degree = sum(a,2);
    expected = eye(13) - (diag(degree)-a)/(max(degree)+1);
    assert(all(isfinite(w(:))) && max(abs(w(:)-expected(:))) < 1e-12, ...
        'Day:Weights', 'Weights disagree with adjacency at hour %d.', h-1);
end
ids = {'PV1','PV2','Hospital','CommCenter','ResArea1','ResArea2'};
agents = {'PVAgent1','PVAgent2','LoadAgent2','LoadAgent4','LoadAgent1','LoadAgent3'};
loadRows = [2 4 1 3];
for k = 1:6
    p = cfg.components(k);
    assert(strcmp(p.id,ids{k}) && strcmp(p.agent,agents{k}), 'Day:Mapping', 'Unexpected component mapping.');
    assert(strcmp(p.electrical_edge,['E_' p.id]), 'Day:Mapping', 'Unexpected electrical edge mapping.');
    expectedField = 'Load_profile'; expectedRow = loadRows(max(1,k-2));
    if k <= 2, expectedField = 'PV_profile'; expectedRow = k; end
    assert(strcmp(p.forecast_field, expectedField) && p.forecast_row == expectedRow, ...
        'Day:Mapping', 'Unexpected forecast mapping.');
    fields = {'enabled','closed','power_scale','effective_scale'};
    for f = fields
        v = p.(f{1});
        assert(numel(v)==24 && all(isfinite(v(:))) && all(v(:)>=0 & v(:)<=1), ...
            'Day:Profile', 'Invalid %s profile for %s.', f{1}, p.id);
    end
    assert(all(p.enabled(:)==0 | p.enabled(:)==1) && all(p.closed(:)==0 | p.closed(:)==1), ...
        'Day:Profile', 'Availability and switch values must be boolean.');
    expected = double(p.enabled(:)).*double(p.closed(:)).*double(p.power_scale(:));
    assert(max(abs(expected-double(p.effective_scale(:)))) < 1e-12, ...
        'Day:Profile', 'Effective scale disagrees with controls.');
end
end
