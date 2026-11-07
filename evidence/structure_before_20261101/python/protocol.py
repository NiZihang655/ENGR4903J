"""9-byte frame contract from the delivered ESP32 receivers. No device IO."""
from sandbox import DEVICE_IDS


def frame_bytes(device,parameters):
    values=tuple(parameters)
    if device not in DEVICE_IDS or len(values)!=5 or any(type(v) is not int or not 0<=v<=255 for v in values):
        raise ValueError('Unknown device or invalid five-byte payload')
    function=0 if 51<=device<=54 else 1
    return bytes((0xAA,0x01,function,*values,0xBB))


def decode_frame(frame):
    if len(frame)!=9 or frame[:2]!=b'\xaa\x01' or frame[-1]!=0xBB:
        raise ValueError('Invalid nine-byte frame')
    return tuple(frame[3:8])
