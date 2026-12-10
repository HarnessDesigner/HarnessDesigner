import harness_designer


class GenAIRequirement(harness_designer.plugins.Requirement):
    import_name = 'google.genai'
    package = 'google-genai>=1.0'


# Always the first thing a plugin does. The first time this file is read the
# call stops the module here (only the data below is wanted, for the list of
# plugins); the second time, when the user has chosen the plugin, it installs
# the requirements and everything under it loads.
harness_designer.plugins.RegisterPlugin(
    # A GUID made ONCE for this plugin (python -c "import uuid; print(uuid.uuid4())") and never changed: it is
    # what identifies the plugin, not the folder name. Do not copy this one.
    plugin_id='fdc1c808-f34c-4b8c-bb11-86c4154dc6a9',
    name='Plugin Name',
    version='1.0.0',
    author='Plugin Author',
    description='',
    license='Plugin License',
    url='Plugin URL',
    support_url='Plugin Support URL',
    icon='path/to/plugin/icon.png',
    requirements=[GenAIRequirement]
)


class ExamplePlugin(harness_designer.plugins.AIPlugin):

    def __init__(self):
        ...
