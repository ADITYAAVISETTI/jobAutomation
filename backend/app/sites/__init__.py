from .ats import ATS_SITES
from .boards import BOARD_SITES
from .indeed import Indeed
from .linkedin import LinkedIn
from .naukri import Naukri
from .wellfound import Wellfound

_ALL = [LinkedIn(), Naukri(), Indeed(), Wellfound(), *BOARD_SITES, *ATS_SITES]
SITES = {s.name: s for s in _ALL}

# Dashboard chart groups (fixed order = fixed colour per group)
GROUPS = {
    "linkedin": "LinkedIn", "naukri": "Naukri", "indeed": "Indeed", "wellfound": "Wellfound",
    "boards": "Other job boards", "ats": "Company career pages",
}
