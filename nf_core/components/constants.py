import os

# Constants for the nf-core/modules repo used throughout the module files
NF_CORE_MODULES_NAME = os.environ.get("NF_CORE_MODULES_NAME", "nf-core")
NF_CORE_MODULES_REMOTE = os.environ.get("NF_CORE_MODULES_REMOTE", "https://github.com/nf-core/modules.git")
NF_CORE_MODULES_DEFAULT_BRANCH = os.environ.get("NF_CORE_MODULES_DEFAULT_BRANCH", "master")

# Resource axes each process label sets in the pipeline template's conf/base.config
PROCESS_LABEL_AXES = {
    "process_cpus_single": {"cpus"},
    "process_cpus_low": {"cpus"},
    "process_cpus_medium": {"cpus"},
    "process_cpus_high": {"cpus"},
    "process_mem_xlow": {"memory"},
    "process_mem_low": {"memory"},
    "process_mem_medium": {"memory"},
    "process_mem_high": {"memory"},
    "process_mem_xhigh": {"memory"},
    "process_mem_xxhigh": {"memory"},
    "process_time_short": {"time"},
    "process_time_medium": {"time"},
    "process_time_long": {"time"},
}
# Other standard labels defined in base.config. These may be combined with a
# resource label, but do not replace one.
STANDARD_PROCESS_LABELS = {"error_ignore", "error_retry", "process_gpu"}
# Deprecated combined labels, kept in base.config for backwards compatibility
LEGACY_PROCESS_LABEL_AXES = {
    **dict.fromkeys(["process_single", "process_low", "process_medium", "process_high"], {"cpus", "memory", "time"}),
    "process_long": {"time"},
    "process_low_memory": {"memory"},
    "process_high_memory": {"memory"},
}
