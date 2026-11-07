function values=day_signal_values(signal)
% Preserve signal component order for both MATLAB timeseries layouts.
data=double(signal.Data);
if ~signal.IsTimeFirst
    dimensions=ndims(data);
    data=permute(data,[dimensions,1:dimensions-1]);
end
values=reshape(data,numel(signal.Time),[]);
end
