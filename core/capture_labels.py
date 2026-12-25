"""Capture labels shared by the Qt and headless interfaces."""


def capture_method_label(method_name):
    return {
        'Vulkan': 'Vulkan (requires obs-vkcapture, Recommended)',
        'PipeWire': 'PipeWire (requires gamescope)',
        'X11_Direct': 'X11_Direct (not supported in gamescope)',
        'WGC': 'WGC - Fast, support HDR (not AutoHDR)',
        'WGC_HDR': 'WGC_HDR - Only use when using AutoHDR (Not Recommended)',
    }.get(method_name, method_name)


def interaction_method_label(method_name):
    return {
        'ProtonPostMessage': 'ProtonPostMessage (Proton subprocess, unconfirmed risk)',
        'libei': 'libei (requires gamescope)',
        'UInput': 'UInput (foreground only)',
    }.get(method_name, method_name)
