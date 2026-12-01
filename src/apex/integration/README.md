# apex.integration - ACCERT coupling

`accert.py` is the ACCERT to APEX bridge. It reads the total OCC from an
ACCERT `*_post_*.csv`, writes it to `overrides.occ` in an APEX scenario, checks
the combination, and can run APEX on the result. It is installed with ACCERT
as the `accert-apex` command.

External values enter APEX through `ExternalOverrides` (`apex/io/inputs.py`).
An external OCC is taken as the USD2025 first-unit cost and is not escalated
again; learning and multi-unit savings still apply to later units. External
FOM, VOM, fuel, and GCC replace the matching APEX cost components.

Usage is described in `docs/source/user/apex/accert_coupling.rst`.
