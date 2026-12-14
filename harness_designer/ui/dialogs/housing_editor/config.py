# © 2025-2026 Kevin G. Schlosser

"""
Canvas and scene configuration of the housing editor dialog's 3D preview.

The dialog keeps its own settings, partly shared with the main 3D editor, so
that its standalone scene does not change the real editor's configuration.
"""

from .... import config as _config


class _Config:
    """
    Container for the housing editor dialog's configuration.

    ``editor_3d`` is a ``ConfigDB`` class, because that is what the canvas's
    ``config`` is checked against.  The outer name starts with an underscore so
    it is never stored (a stored ``editor_3d`` would share the real editor's
    table); ``Config``, below the class, is the name the dialog imports.
    """

    class editor_3d(metaclass=_config.ConfigDB):
        """
        3D preview settings of the housing editor dialog.

        ``lighting``, ``keyboard_settings``, ``input``, ``selected_color`` and
        ``background_color`` are the main 3D editor's own settings.  Everything
        else is defined here.
        """

        lighting = _config.Config.editor_3d.lighting
        keyboard_settings = _config.Config.editor_3d.keyboard_settings

        input = _config.Config.editor_3d.input
        selected_color = _config.Config.editor_3d.selected_color
        background_color = _config.Config.editor_3d.background_color

        class headlight:
            """
            Camera headlight settings.
            """

            enable = False
            cutoff = 8.0
            dissipate = 50.0
            color = [0.6, 0.6, 0.4, 0.8]

        class virtual_canvas:
            """
            Size of the virtual canvas in pixels.
            """

            width = 1920
            height = 1080

        class floor:
            """
            Floor plane, grid and reflection settings of the preview scene.
            """

            enable = False
            ground_height = 0.0
            size = 2000
            enable_floor_lock = False

            class grid:
                """
                Floor grid appearance settings.
                """

                primary_color = [0.2039, 0.2549, 0.2902, 0.0]
                secondary_color = [0.2925, 0.3430, 0.3430, 0.0]

                primary_line_color = [0.87, 0.88, 0.92, 0.0]
                secondary_line_color = [0.57, 0.59, 0.65, 0.0]
                primary_line_width = 0.8
                secondary_line_width = 0.25

                secondary_lines_per_tile = 4

                secondary_line_pattern = 0x0B2664D0
                # 0000 1011 0010 0110 0110 0100 1101 0000
                secondary_line_shift = False

                size = 80
                enable = False

            class reflections:
                """
                Floor reflection settings.
                """

                enable = False
                strength = 50.0

        class renderer:
            """
            Smooth shading switches, one per kind of object.
            """

            smooth_covers = False
            smooth_boots = True
            smooth_housings = False
            smooth_wires = True
            smooth_bundles = True
            smooth_seals = True
            smooth_cpa_locks = False
            smooth_tpa_locks = False
            smooth_terminals = False

        class focal_target:
            """
            Settings of the camera focal point marker.
            """

            enable = False
            color = [1.0, 0.4, 0.4, 1.0]
            radius = 0.25

        class axis_overlay:
            """
            Settings of the orientation axis overlay.
            """

            is_visible = False
            size = (35, 35)
            position = (0, 0)


Config = _Config
