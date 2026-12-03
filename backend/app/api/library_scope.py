"""Which series are in a profile's library.

A profile's library is what its own lists hold. The manager's also takes in
every series no list holds at all - imported PDFs, J-Novel Club volumes - which
are the manager's by default because no one else could have brought them in.

A SQL fragment rather than a function, because every screen that needs it is
one query and a second round trip per series would multiply with the library.
Correlated on `s.id`, so the query using it must alias series as `s`.
"""

from typing import Any

from app.profiles import Profile

IN_LIBRARY = """
(exists (select 1 from list_entry le
          where le.series_id = s.id and le.profile_id = :profile_id)
 or (cast(:is_manager as boolean)
     and not exists (select 1 from list_entry le where le.series_id = s.id)))
"""

# Narrower than IN_LIBRARY: the series the profile is reading right now.
# Notifications about new chapters use this so a backlog on plan_to_read,
# a completed series the source keeps releasing extras for, or something
# the user dropped stop ringing the bell. The manager keeps the unclaimed
# fallback for the same reason the library does: J-Novel volumes, imports
# and anything no list holds have no list_entry to carry a status at all.
IN_READING = """
(exists (select 1 from list_entry le
          where le.series_id = s.id and le.profile_id = :profile_id
            and le.status = 'reading')
 or (cast(:is_manager as boolean)
     and not exists (select 1 from list_entry le where le.series_id = s.id)))
"""


def params(profile: Profile) -> dict[str, Any]:
    return {"profile_id": profile.id, "is_manager": profile.is_manager}
