"""A tiny behaviour-tree engine. The whole thing is this file.

A behaviour tree is ticked (called) many times per second, starting at the root. Each node
answers with one of three statuses:
    SUCCESS   done, it worked
    FAILURE   done, it didn't work (or: a condition is false)
    RUNNING   not done yet, tick me again next time

Node types:
    Condition(name, fn)        a question about the world: fn(percepts) -> True/False. Never RUNNING.
    Action                     does something; subclass it:
                                   start(percepts)  once, when the action begins
                                   run(percepts)    every tick, returns a Status
    Sequence(name, children)   "do these in order": ticks children left to right; stops at the
                               first one that is not SUCCESS and returns that. SUCCESS when all are.
                               memory=True: children that already succeeded are not re-ticked
                               (used for the mission: once the rocks are reached, move on).
    Fallback(name, children)   "try these in order": ticks children left to right; stops at the
                               first one that is not FAILURE and returns that. FAILURE when all fail.
                               No memory: every tick starts again at the first child, so a
                               higher-priority child takes over as soon as it can.
    Repeat(name, child)        ticks the child; when it succeeds, resets it and starts it again.

`percepts` is what the robot currently knows, passed down to every node on every tick. The engine
doesn't look inside it. In this robot it is read-only (planner/percepts.py): a node can read it
but can't write into it. What the tree *wants* is not written anywhere. It is the running leaf
itself (running_leaf() below): planner/__main__.py asks it for its goal after each tick.

Every status change is reported to a listener (on_change), so the log shows what the tree
decided and when, without printing every tick.
"""
from enum import Enum


class Status(Enum):
    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"
    RUNNING = "RUNNING"


class Node:
    def __init__(self, name, children=()):
        self.name = name
        self.children = list(children)
        self.parent = None
        for c in self.children:
            c.parent = self
        self.status = None                 # None = not ticked since the last reset
        self.on_change = None              # set by BehaviorTree

    @property
    def path(self):
        """'mission › GoTo ROCKS › Search for ROCKS' (the root is left out)."""
        names, n = [], self
        while n.parent is not None:
            names.append(n.name)
            n = n.parent
        return " › ".join(reversed(names)) or self.name

    def tick(self, percepts):
        new = self.update(percepts)
        if new != self.status and self.on_change:
            self.on_change(self, self.status, new)
        self.status = new
        return new

    def update(self, percepts):
        raise NotImplementedError

    def reset(self):
        """Forget progress (this node and everything below it), e.g. before running it again."""
        self.status = None
        for c in self.children:
            c.reset()


class Condition(Node):
    def __init__(self, name, fn):
        super().__init__(name)
        self.fn = fn

    def update(self, percepts):
        return Status.SUCCESS if self.fn(percepts) else Status.FAILURE


class Action(Node):
    def update(self, percepts):
        if self.status != Status.RUNNING:   # first tick, or ticked again after it finished/was halted
            self.start(percepts)
        return self.run(percepts)

    def start(self, percepts):
        pass

    def run(self, percepts):
        raise NotImplementedError


class Sequence(Node):
    def __init__(self, name, children, memory=False):
        super().__init__(name, children)
        self.memory = memory
        self.current = 0                    # with memory: the child we are at

    def update(self, percepts):
        start = self.current if self.memory else 0
        for i in range(start, len(self.children)):
            s = self.children[i].tick(percepts)
            if s != Status.SUCCESS:
                self.current = i if s == Status.RUNNING else 0
                self._halt_after(i)
                return s
        self.current = 0
        return Status.SUCCESS

    def _halt_after(self, i):
        for c in self.children[i + 1:]:
            c.reset()

    def reset(self):
        super().reset()
        self.current = 0


class Fallback(Node):
    def update(self, percepts):
        for i, child in enumerate(self.children):
            s = child.tick(percepts)
            if s != Status.FAILURE:
                for c in self.children[i + 1:]:   # a higher-priority child took over:
                    c.reset()                     # stop the lower ones (e.g. stop searching)
                return s
        return Status.FAILURE


class Repeat(Node):
    def __init__(self, name, child):
        super().__init__(name, [child])
        self.laps = 0

    def update(self, percepts):
        s = self.children[0].tick(percepts)
        if s == Status.SUCCESS:
            self.laps += 1
            self.children[0].reset()
            return Status.RUNNING
        return s


class BehaviorTree:
    """The root plus a listener for status changes."""

    def __init__(self, root, on_change=None):
        self.root = root
        for n in self.nodes():
            n.on_change = on_change

    def nodes(self, node=None):
        node = node or self.root
        yield node
        for c in node.children:
            yield from self.nodes(c)

    def tick(self, percepts):
        return self.root.tick(percepts)

    def active_path(self):
        """The chain of RUNNING nodes from the root down: what the robot is doing right now."""
        n = self.root
        while True:
            running = [c for c in n.children if c.status == Status.RUNNING]
            if not running:
                return n.path
            n = running[0]

    def running_leaf(self):
        """The RUNNING node at the bottom of the active path (None if the root isn't RUNNING).
        Without Parallel nodes there is at most one: the one action the robot is doing now."""
        n = self.root
        if n.status != Status.RUNNING:
            return None
        while True:
            running = [c for c in n.children if c.status == Status.RUNNING]
            if not running:
                return n
            n = running[0]

    def ascii(self, node=None, indent=""):
        """The tree as text, with the last status of every node (for the terminal and the docs)."""
        node = node or self.root
        status = node.status.value if node.status else "-"
        lines = [f"{indent}{type(node).__name__} '{node.name}' [{status}]"]
        for c in node.children:
            lines.append(self.ascii(c, indent + "    "))
        return "\n".join(lines)
