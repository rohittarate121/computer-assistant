"""The Gate 2 allow-list: which fields of each tool the AI may see. One file to review.

For each tool: True means "send this value", and a dict means "send only the listed
fields inside it". A tool that is not listed here sends nothing, so a new tool stays
private until someone reviews its fields and adds them here.
"""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

SAFE_FIELDS: Mapping[str, Any] = MappingProxyType(
    {
        "get_os_info": {
            "system": True,
            "name": True,
            "version": True,
            "architecture": True,
            "kernel": True,
        },
        "get_cpu_info": {
            "model": True,
            "physical_cores": True,
            "logical_processors": True,
            "architecture": True,
        },
        "get_memory_info": {
            "usable_gb": True,
            "available_gb": True,
            "used_percent": True,
        },
        "get_memory_slots": {
            "slots_total": True,
            "slots_used": True,
            "modules_total_gb": True,
            "reported_max_gb": True,
            "modules": {"size_gb": True, "speed_mhz": True, "memory_type": True},
        },
        "get_disks": {
            "system_drive_total_gb": True,
            "system_drive_free_gb": True,
            "system_drive_used_percent": True,
            "disks": {"size_gb": True, "media_type": True},
        },
    }
)
