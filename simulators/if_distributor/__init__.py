from simulators.utils import get_multitype_systems
from simulators.common import MultiTypeSystem


servers = [
    ({'address': ('0.0.0.0', 12000)}, {'system_type': 'IFD'}),
    ({'address': ('0.0.0.0', 12001)}, {'system_type': 'IFD_14_channels'}),
]


class System(MultiTypeSystem):
    systems = get_multitype_systems(__file__)
