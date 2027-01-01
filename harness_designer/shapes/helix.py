# © 2025-2026 Kevin G. Schlosser

"""
The pitch of the stripe wound round a wire.

The stripe itself is drawn by the tube renderer (``objects/mixins/tube.py``).
"""


# Real-world mm per full turn of a wire's stripe. Fixed, so every wire shows the same
# turn spacing whatever its diameter or length. Purely a visual-tuning constant --
# adjust to taste.
PITCH_MM = 60.0
