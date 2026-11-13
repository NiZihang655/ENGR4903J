function test_storage_allowed_power
% Exercise the same limiter installed in each native DESD power/control path.
caps = [12000 9000 16000 10000];
ratings = [3000 1800 4000 2000];
for k=1:4
    cap=caps(k); rated=ratings(k);
    allowed=@(request,energy) storage_allowed_power(request,energy,0.1*cap,0.8*cap,-rated,rated);
    assert(allowed(rated,0.2*cap)==rated);
    assert(allowed(rated,0.15*cap)>0);
    assert(allowed(rated,0.1*cap)==0);
    assert(allowed(-rated,0.1*cap)==-rated);
    assert(allowed(-rated,0.8*cap)==0);
    energy=0.101*cap;
    for n=1:60
        watts=allowed(rated,energy);
        energy=energy-watts/60; % one 60-second electrical update
        assert(energy>=0.1*cap-1e-9);
    end
    assert(abs(energy-0.1*cap)<1e-8);
    assert(allowed(-rated,energy)<0);
end
end
