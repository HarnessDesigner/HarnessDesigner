# © 2025-2026 Kevin G. Schlosser

"""TE Connectivity parts: the parts provider plugin the application ships with.

It is also the example of how a provider plugin is put together
(``plugins/scraper/SCRAPER_PLUGIN_DESIGN.md``).
"""

import harness_designer


# the plugin's identity: never change it
PLUGIN_ID = 'f51bc2f2-fb84-4830-a9e9-d8f89ece0cbc'


harness_designer.plugins.RegisterPlugin(
    plugin_id=PLUGIN_ID,
    name='TE Connectivity Parts',
    version='1.0.0',
    author='Harness Designer',
    description='Looks up TE Connectivity parts (te.com) and their documents so they can be added to the catalog.',
    plugin_type=harness_designer.plugins.PLUGIN_TYPE_SCRAPER,
    license='Same as Harness Designer',
    url='https://www.te.com',
    support_url=''
)


from . import provider as _provider  # NOQA: E402


TEParts = _provider.TEParts
