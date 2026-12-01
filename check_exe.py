import struct

exe_path = r'C:\flastools\flastools\dist\NexusFlashStudio\NexusFlashStudio.exe'

with open(exe_path, 'rb') as f:
    dos_header = f.read(64)
    pe_offset = struct.unpack('@I', dos_header[60:64])[0]
    f.seek(pe_offset)
    sig = f.read(4)
    coff = f.read(20)
    machine = struct.unpack('<H', coff[0:2])[0]
    num_sections = struct.unpack('<H', coff[2:4])[0]
    opt_offset = 24 + pe_offset + 4
    f.seek(opt_offset)
    is_plus = struct.unpack('<H', f.read(2))[0] == 0x20b
    if is_plus:
        subsystem_offset = 96
    else:
        subsystem_offset = 92
    f.seek(pe_offset + 4 + 20 + subsystem_offset)
    subsystem = struct.unpack('<H', f.read(2))[0]
    
    subsystems = {
        2: 'Windows GUI (no console)',
        3: 'Windows CUI (console)',
        5: 'OS/2 CUI',
        7: 'Native Win32',
    }
    
    print(f'Subsystem: {subsystems.get(subsystem, "Unknown")} (value: {subsystem})')
    print(f'Machine: {hex(machine)}')