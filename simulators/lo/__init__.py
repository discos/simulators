# Authors:
#   Giuseppe Carboni <giuseppe.carboni@inaf.it>
#   Lorenzo Monti <lorenzo.monti@inaf.it>

from simulators.utils import get_multitype_systems
from simulators.common import MultiTypeSystem


servers = [
    ({'address': ('0.0.0.0', 12700)}, {'system_type': 'generic_LO'}),  # CBAND
    ({'address': ('0.0.0.0', 12701)}, {'system_type': 'generic_LO'}),  # CLOW
    ({'address': ('0.0.0.0', 12702)}, {'system_type': 'generic_LO'}),  # KBAND
    ({'address': ('0.0.0.0', 12703)}, {'system_type': 'w_LO'}),        # WBAND
    ({'address': ('0.0.0.0', 12704)}, {'system_type': 'generic_LO'}),  # KQW_WH
    ({'address': ('0.0.0.0', 12705)}, {'system_type': 'generic_LO'}),  # KQW_WL
    ({'address': ('0.0.0.0', 12706)}, {'system_type': 'generic_LO'}),  # KQW_Q
]


class System(MultiTypeSystem):
    systems = get_multitype_systems(__file__)
