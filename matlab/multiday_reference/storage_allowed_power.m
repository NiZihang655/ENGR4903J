function allowed = storage_allowed_power(request,energy,emin,emax,pmin,pmax)
% Positive watts discharge. Reserve two 60 s electrical updates of margin.
%#codegen
wattsPerWh = 3600 / 120;
discharge = min(pmax, wattsPerWh * max(0, energy - emin));
charge = max(pmin, -wattsPerWh * max(0, emax - energy));
allowed = min(discharge, max(charge, request));
end
