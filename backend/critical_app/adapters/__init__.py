"""Implemented official source listing adapters."""

from .north_institutions import ADAPTERS as NORTH_INSTITUTION_ADAPTERS
from .bilaspur import BilaspurAdapter
from .chamba import ADAPTER as CHAMBA_ADAPTER
from .gem import GeMAdapter
from .gem_global import GeMGlobalAdapter
from .haryana_bps import ADAPTER as BPS_ADAPTER
from .himalayan_institutions import ADAPTERS as HIMALAYAN_ADAPTERS
from .regional_notices import ADAPTERS as REGIONAL_NOTICE_ADAPTERS
from .punjab_bfuhs import ADAPTER as BFUHS_ADAPTER
from .hites import ADAPTER as HITES_ADAPTER
from .hll import ADAPTER as HLL_ADAPTER
from .hmscl_rate_contracts import HMSCL_RATE_CONTRACTS_ADAPTER
from .institutional import IGMC_ADAPTER
from .jkmscl import JKMSCLAdapter
from .amritsar import ADAPTER as AMRITSAR_ADAPTER
from .kcgmc_expansion import ExpandedKCGMCAdapter
from .uhsr_quotations import UHSRQuotationsAdapter
from .nic_portal import nic_adapters
from .punjab_institutions import ICMR_ADAPTER, NHM_ADAPTER, PATIALA_ADAPTER
from .rishikesh import RishikeshAdapter
from .shkm import ADAPTER as SHKM_ADAPTER
from .skims import ADAPTER as SKIMS_ADAPTER
from .types import FetchedPage, FetchError, PageSpec, PersistedPage, SourceAdapter

ADAPTERS: dict[str, SourceAdapter] = {
    **NORTH_INSTITUTION_ADAPTERS,
    **HIMALAYAN_ADAPTERS,
    **REGIONAL_NOTICE_ADAPTERS,
    BPS_ADAPTER.source: BPS_ADAPTER,
    BFUHS_ADAPTER.source: BFUHS_ADAPTER,
    "aiims-bilaspur": BilaspurAdapter(),
    "aiims-rishikesh": RishikeshAdapter(),
    CHAMBA_ADAPTER.source: CHAMBA_ADAPTER,
    "gem": GeMAdapter(),
    "gem-global": GeMGlobalAdapter(),
    HITES_ADAPTER.source: HITES_ADAPTER,
    HLL_ADAPTER.source: HLL_ADAPTER,
    HMSCL_RATE_CONTRACTS_ADAPTER.source: HMSCL_RATE_CONTRACTS_ADAPTER,
    ICMR_ADAPTER.source: ICMR_ADAPTER,
    IGMC_ADAPTER.source: IGMC_ADAPTER,
    "jkmscl": JKMSCLAdapter(),
    "kcgmc-karnal": ExpandedKCGMCAdapter(),
    AMRITSAR_ADAPTER.source: AMRITSAR_ADAPTER,
    NHM_ADAPTER.source: NHM_ADAPTER,
    PATIALA_ADAPTER.source: PATIALA_ADAPTER,
    SHKM_ADAPTER.source: SHKM_ADAPTER,
    SKIMS_ADAPTER.source: SKIMS_ADAPTER,
    "uhsr-rohtak": UHSRQuotationsAdapter(),
    **nic_adapters(),
}

__all__ = ["ADAPTERS", "FetchError", "FetchedPage", "PageSpec", "PersistedPage"]
