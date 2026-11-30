from simulators.utils import get_multitype_systems
from simulators.common import MultiTypeSystem


servers = [
    ({'address': ('0.0.0.0', 12801)}, {'system_type': 'sardara'}),
    ({'address': ('0.0.0.0', 12802)}, {'system_type': 'mistral'}),
]


class System(MultiTypeSystem):
    systems = get_multitype_systems(__file__)
