"""Tow physics for the peg board: a harness is dragged the way one lying on a floor is dragged.

Everything on the board that keeps its shape (a connector, a transition, a free bundle end, a cable
breakout) is a :class:`Body`, and every bundle and every piece of wire outside a bundle is a
:class:`Rope` between two of them. Dragging a body drags whatever hangs on it, outward one body at a time:
a rope that would become longer than it is drags the body at its far end along the rope's own direction,
turning it to trail behind. So the branches of a transition are each pulled their own way, not the way the
mouse goes. Nothing is anchored, so no move is ever refused.

Slack only comes from pushing a connector back toward its bundle: the wires sticking out take it up until
they span half their length, then they push the free end of the first bundle, which takes it up as bends.
Nothing beyond that bundle is ever pushed; a connector that goes on past it pulls the slack back out.

Pure geometry: nothing here reads or writes the project.
"""

import math

from .. import check_types as _check_types


_STEP_MM = 2.0
_MAX_STEPS = 100
_PASSES = 32
_SWEEPS = 16
_TOLERANCE_MM = 0.01
_MIN_GYRATION_MM = 4.0
_TAUT_MM = 0.05  # a watched rope with less slack than this has had its slack taken out
_HALVINGS = 8  # how finely a sub-step is cut to stop where the slack runs out


class Body:
    """A rigid thing on the board: its points keep their places relative to each other."""

    __slots__ = ('x', 'z', 'turn', 'can_turn', 'gyration', 'offsets', 'aim', 'aim_heading')

    @_check_types.do
    def __init__(self, x: float, z: float, can_turn: bool) -> None:
        """Create a body around a reference position.

        :param x: Board X of the reference position.
        :type x: float
        :param z: Board Z of the reference position.
        :type z: float
        :param can_turn: ``True`` when pulling on the body turns it as well as moving it.
        :type can_turn: bool
        :returns: Nothing.
        :rtype: None
        """
        self.x: float = x
        self.z: float = z
        self.turn: float = 0.0
        self.can_turn: bool = can_turn
        self.gyration: float = _MIN_GYRATION_MM
        self.offsets: dict[bytes, tuple[float, float]] = {}
        self.aim: "tuple[Body, tuple[float, float]] | None" = None
        self.aim_heading: float = 0.0

    @_check_types.do
    def offset_of(self, xz: tuple[float, float]) -> tuple[float, float]:
        """Where a board position sits on this body, before it has moved.

        :param xz: The board position.
        :type xz: tuple[float, float]
        :returns: The position relative to the body's reference position.
        :rtype: tuple[float, float]
        """
        return xz[0] - self.x, xz[1] - self.z

    @_check_types.do
    def place(self, offset: tuple[float, float]) -> tuple[float, float]:
        """Where a place on this body is on the board now.

        :param offset: The place, as :meth:`offset_of` returns it.
        :type offset: tuple[float, float]
        :returns: The board position.
        :rtype: tuple[float, float]
        """
        cos_turn = math.cos(self.turn)
        sin_turn = math.sin(self.turn)
        return (
            self.x + offset[0] * cos_turn + offset[1] * sin_turn,
            self.z - offset[0] * sin_turn + offset[1] * cos_turn)

    @_check_types.do
    def aim_at(self, other: "Body", offset: tuple[float, float]) -> None:
        """Keep this body turned the same way toward a place on another body.

        Used for a free bundle end, whose wire exits follow the direction of the bundle.

        :param other: The body to stay turned toward.
        :type other: Body
        :param offset: The place on it.
        :type offset: tuple[float, float]
        :returns: Nothing.
        :rtype: None
        """
        x, z = other.place(offset)
        self.aim = (other, offset)
        self.aim_heading = math.atan2(z - self.z, x - self.x)

    @_check_types.do
    def face(self) -> None:
        """Turn toward the place given to :meth:`aim_at`, if there is one.

        :returns: Nothing.
        :rtype: None
        """
        if self.aim is None:
            return

        x, z = self.aim[0].place(self.aim[1])
        if math.hypot(x - self.x, z - self.z) > _TOLERANCE_MM:
            self.turn = self.aim_heading - math.atan2(z - self.z, x - self.x)


class Rope:
    """A bundle, or a piece of wire outside the bundles, between a place on one body and one on another."""

    __slots__ = ('a', 'a_offset', 'b', 'b_offset', 'longest', 'shortest')

    @_check_types.do
    def __init__(
        self, a: Body, a_offset: tuple[float, float], b: Body, b_offset: tuple[float, float],
        longest: float, shortest: float = 0.0
    ) -> None:
        """Tie two bodies together.

        :param a: The body at one end.
        :type a: Body
        :param a_offset: Where the rope leaves it.
        :type a_offset: tuple[float, float]
        :param b: The body at the other end.
        :type b: Body
        :param b_offset: Where the rope leaves it.
        :type b_offset: tuple[float, float]
        :param longest: The farthest the two places can get from each other.
        :type longest: float
        :param shortest: The closest they can get, for a rope that is pushed (see :func:`tow`).
        :type shortest: float
        :returns: Nothing.
        :rtype: None
        """
        self.a = a
        self.a_offset = a_offset
        self.b = b
        self.b_offset = b_offset
        self.longest = longest
        self.shortest = shortest

    @_check_types.do
    def span(self) -> float:
        """The straight distance between the rope's two ends now.

        :returns: The distance in mm.
        :rtype: float
        """
        return math.dist(self.a.place(self.a_offset), self.b.place(self.b_offset))

    @_check_types.do
    def ends_from(self, body: Body) -> tuple[tuple[float, float], "Body", tuple[float, float]]:
        """The rope seen from one of its bodies.

        :param body: One of the rope's two bodies.
        :type body: Body
        :returns: The rope's place on ``body``, the other body and the rope's place on that one.
        :rtype: tuple[tuple[float, float], Body, tuple[float, float]]
        """
        if body is self.a:
            return self.a_offset, self.b, self.b_offset

        return self.b_offset, self.a, self.a_offset


@_check_types.do
def _drag(body: Body, offset: tuple[float, float], toward: tuple[float, float], amount: float) -> None:
    """Drag one place of a body toward a position by a distance.

    A body that can turn gives way by both moving and turning, so that it comes to trail behind the pull.
    A negative distance moves it away from the position instead.

    :param body: The body to move.
    :type body: Body
    :param offset: The place on it being dragged.
    :type offset: tuple[float, float]
    :param toward: The position dragged toward.
    :type toward: tuple[float, float]
    :param amount: How far the place has to travel, in mm.
    :type amount: float
    :returns: Nothing.
    :rtype: None
    """
    x, z = body.place(offset)
    distance = math.hypot(toward[0] - x, toward[1] - z)
    if distance < 1e-9:
        return

    nx = (toward[0] - x) / distance
    nz = (toward[1] - z) / distance

    if not body.can_turn:
        body.x += nx * amount
        body.z += nz * amount
        return

    lever = (z - body.z) * nx - (x - body.x) * nz
    step = amount / (1.0 + (lever / body.gyration) ** 2)
    body.x += nx * step
    body.z += nz * step
    body.turn += step * lever / body.gyration ** 2


@_check_types.do
def _push(pushes: list[Rope], tethers: dict[Body, list[Rope]]) -> None:
    """Move what a pushed rope's far body would be squeezed into, without moving anything beyond it.

    :param pushes: Ropes that push, from ``a`` onto ``b``, in the order they are applied.
    :type pushes: list[Rope]
    :param tethers: For each body that can be pushed, the ropes that hold it in place (its bundles).
    :type tethers: dict[Body, list[Rope]]
    :returns: Nothing.
    :rtype: None
    """
    for rope in pushes:
        short = rope.shortest - rope.span()
        if short <= _TOLERANCE_MM:
            continue

        body = rope.b
        _drag(body, rope.b_offset, rope.a.place(rope.a_offset), -short)

        # the bundle holds its free end: whatever the push asked for, the end stays within the
        # bundle's length of its other end, which is never moved by a push
        for _ in range(_PASSES):
            worst = 0.0
            for tether in tethers.get(body, []):
                offset, other, other_offset = tether.ends_from(body)
                span = tether.span()
                excess = max(span - tether.longest, 0.0)
                if span < tether.shortest:
                    excess = span - tether.shortest

                if abs(excess) > _TOLERANCE_MM:
                    _drag(body, offset, other.place(other_offset), excess)
                    worst = max(worst, abs(excess))

            if worst <= _TOLERANCE_MM:
                break


@_check_types.do
def _pull(body: Body, ropes: list[Rope]) -> None:
    """Drag a body until none of the ropes to the bodies nearer the drag is longer than it can be.

    :param body: The body that follows.
    :type body: Body
    :param ropes: Its ropes to bodies nearer the drag.
    :type ropes: list[Rope]
    :returns: Nothing.
    :rtype: None
    """
    for _ in range(_PASSES):
        worst = 0.0
        for rope in ropes:
            excess = rope.span() - rope.longest
            if excess <= _TOLERANCE_MM:
                continue

            offset, other, other_offset = rope.ends_from(body)
            _drag(body, offset, other.place(other_offset), excess)
            body.face()
            worst = max(worst, excess)

        if worst <= _TOLERANCE_MM:
            return


@_check_types.do
def _settle(ropes: list[Rope], depths: dict[Body, int]) -> None:
    """Take up what is left over where ropes form a loop: the body farther from the drag gives way.

    :param ropes: Every rope between bodies the drag reaches.
    :type ropes: list[Rope]
    :param depths: How many ropes each body is from the dragged ones; 0 is a dragged body.
    :type depths: dict[Body, int]
    :returns: Nothing.
    :rtype: None
    """
    for _ in range(_SWEEPS):
        worst = 0.0
        for rope in ropes:
            excess = rope.span() - rope.longest
            a_depth = depths[rope.a]
            b_depth = depths[rope.b]
            if excess <= _TOLERANCE_MM or (a_depth == 0 and b_depth == 0):
                continue

            worst = max(worst, excess)
            a_xz = rope.a.place(rope.a_offset)
            b_xz = rope.b.place(rope.b_offset)
            if a_depth > b_depth:
                _drag(rope.a, rope.a_offset, b_xz, excess)
            elif b_depth > a_depth:
                _drag(rope.b, rope.b_offset, a_xz, excess)
            else:
                _drag(rope.a, rope.a_offset, b_xz, excess / 2.0)
                _drag(rope.b, rope.b_offset, a_xz, excess / 2.0)

            rope.a.face()
            rope.b.face()

        if worst <= _TOLERANCE_MM:
            return


@_check_types.do
def _restore(states: list[tuple[Body, float, float, float]]) -> None:
    """
    Put bodies back where they were.

    :param states: ``(body, x, z, turn)`` for each.
    :type states: list[tuple[:class:`Body`, float, float, float]]
    """

    for body, x, z, turn in states:
        body.x = x
        body.z = z
        body.turn = turn


@_check_types.do
def _taut(ropes: list[Rope]) -> bool:
    """
    Whether any rope has run out of slack.

    :param ropes: The ropes to look at.
    :type ropes: list[:class:`Rope`]

    :returns: ``True`` when one of them is straight.
    :rtype: bool
    """

    return any(rope.longest - rope.span() <= _TAUT_MM for rope in ropes)


@_check_types.do
def tow(
    moves: list[tuple[Body, float, float]], ropes: list[Rope], pushes: list[Rope], tethers: dict[Body, list[Rope]],
    watched: list[Rope]
) -> float:
    """Move the held bodies and let everything tied to them follow.

    The bodies are changed in place. The move is made in small steps so that what follows takes the path a
    dragged harness would.

    :param moves: ``(body, dx, dz)`` for every held body: where the drag puts it, relative to where it is.
        A move of ``(0, 0)`` holds a body still while the ropes on it are satisfied.
    :type moves: list[tuple[Body, float, float]]
    :param ropes: Every rope.
    :type ropes: list[Rope]
    :param pushes: Ropes from a held connector that push what they approach, in the order applied.
    :type pushes: list[Rope]
    :param tethers: For each body that can be pushed, the ropes that hold it in place.
    :type tethers: dict[Body, list[Rope]]
    :param watched: Ropes that had slack to take out. The move stops the moment any of them is straight.
    :type watched: list[:class:`Rope`]

    :returns: How much of the move was made, ``1.0`` for all of it.
    :rtype: float
    """
    hanging: dict[Body, list[Rope]] = {}
    for rope in ropes:
        hanging.setdefault(rope.a, []).append(rope)
        hanging.setdefault(rope.b, []).append(rope)

    for body, own in hanging.items():
        radii = [math.hypot(*rope.ends_from(body)[0]) for rope in own]
        body.gyration = max(_MIN_GYRATION_MM, sum(radii) / len(radii))

    depths = {body: 0 for body, _, _ in moves}
    order = []
    queue = list(depths)
    while queue:
        body = queue.pop(0)
        for rope in hanging.get(body, []):
            other = rope.ends_from(body)[1]
            if other not in depths:
                depths[other] = depths[body] + 1
                order.append(other)
                queue.append(other)

    nearer = {
        body: [rope for rope in hanging[body] if depths[rope.ends_from(body)[1]] < depths[body]]
        for body in order}
    reached = [rope for rope in ropes if rope.a in depths]

    longest_move = max((math.hypot(dx, dz) for _, dx, dz in moves), default=0.0)
    steps = min(max(math.ceil(longest_move / _STEP_MM), 1), _MAX_STEPS)

    def advance(fraction: float) -> None:
        """
        Make one piece of the move and let everything follow.

        :param fraction: How much of the whole move this piece is.
        :type fraction: float
        """

        for moved, dx, dz in moves:
            moved.x += dx * fraction
            moved.z += dz * fraction

        for follower in depths:
            follower.face()

        _push(pushes, tethers)

        for follower in order:
            follower.face()
            _pull(follower, nearer[follower])

        _settle(reached, depths)

        for follower in depths:
            follower.face()

    bodies = {body for rope in (*ropes, *pushes) for body in (rope.a, rope.b)}
    bodies.update(body for body, _, _ in moves)
    share = 1.0 / steps

    for number in range(steps):
        before = [(body, body.x, body.z, body.turn) for body in bodies]
        advance(share)

        if not _taut(watched):
            continue

        # the slack is out somewhere: take only as much of this step as that needed
        low = 0.0
        high = share
        for _ in range(_HALVINGS):
            middle = (low + high) / 2.0
            _restore(before)
            advance(middle)

            if _taut(watched):
                high = middle
            else:
                low = middle

        _restore(before)
        advance(high)

        return number * share + high

    return 1.0
