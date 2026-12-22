# Copyright (C) 2012-2025 Ben Kurtovic <ben.kurtovic@gmail.com>
# Copyright (C) 2019-2020 Yuri Astrakhan <YuriAstrakhan@gmail.com>
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

from __future__ import annotations

from bisect import bisect_left
from typing import Any
from weakref import ref

from .list_proxy import ListProxy
from .utils import _SliceNormalizerMixIn, inheritdoc


class SmartList(list, _SliceNormalizerMixIn):
    """Implements the ``list`` interface with special handling of sublists.

    When a sublist is created (by ``list[i:j]``), any changes made to this
    list (such as the addition, removal, or replacement of elements) will be
    reflected in the sublist, or vice-versa, to the greatest degree possible.
    This is implemented by having sublists - instances of the
    :class:`.ListProxy` type - dynamically determine their elements by storing
    their slice info and retrieving that slice from the parent. Methods that
    change the size of the list also change the slice info. For example::

        >>> parent = SmartList([0, 1, 2, 3])
        >>> parent
        [0, 1, 2, 3]
        >>> child = parent[2:]
        >>> child
        [2, 3]
        >>> child.append(4)
        >>> child
        [2, 3, 4]
        >>> parent
        [0, 1, 2, 3, 4]
    """

    __slots__ = ("_children",)

    def __new__(cls, *args, **kwargs):
        obj = super().__new__(cls, *args, **kwargs)
        obj._children = {}
        return obj

    def __reduce_ex__(self, protocol: Any) -> tuple:
        # Detach children when pickling
        return (SmartList, (), None, iter(self))

    def __getitem__(self, key):
        if not isinstance(key, slice):
            return super().__getitem__(key)
        key = self._normalize_slice(key, clamp=False)
        sliceinfo = [key.start, key.stop, key.step]
        child = ListProxy(self, sliceinfo)
        child_ref = ref(child, self._delete_child)
        self._children[id(child_ref)] = (child_ref, sliceinfo)
        return child

    def __setitem__(self, key, item):
        if not isinstance(key, slice):
            super().__setitem__(key, item)
            return
        self._set_slice(key, item)

    def __delitem__(self, key):
        size = len(self)
        super().__delitem__(key)
        removed = range(size)[key]
        if isinstance(removed, int):
            removed = range(removed, removed + 1)
        elif removed.step < 0:
            removed = removed[::-1]
        for _, info in self._children.values():
            # Move each index back by the number of items removed before it
            info[0] -= bisect_left(removed, info[0])
            if info[1] is not None:
                info[1] -= bisect_left(removed, info[1])

    def __add__(self, other):
        return SmartList(list(self) + other)

    def __radd__(self, other):
        return SmartList(other + list(self))

    def __iadd__(self, other):
        self.extend(other)
        return self

    def _set_slice(self, key, item, source=None):
        """Replace the slice *key* with *item* and update our children.

        *source* is the slice info of the child that is making the change, if
        any. Items that a child adds at its own start or end belong to it, and
        not to the children next to it.
        """
        item = list(item)
        size = len(self)
        start, stop, step = key.indices(size)
        super().__setitem__(key, item)
        if step != 1:  # Extended slices can't change the size of the list
            return
        stop = max(start, stop)
        new_stop = start + len(item)

        inserting = start == stop
        appending = prepending = False
        if source is not None and inserting:
            appending = start == (size if source[1] is None else source[1])
            prepending = start == source[0] and not appending

        def move(index, move_if_at_start):
            if index < start or (index == start and not move_if_at_start):
                return index
            if index < stop:  # The item at this index was replaced
                return min(index, new_stop)
            return index + new_stop - stop

        for _, info in self._children.values():
            is_other = info is not source
            info[0] = move(info[0], appending and is_other)
            if info[1] is not None:
                info[1] = move(info[1], inserting and not (prepending and is_other))

    def _delete_child(self, child_ref):
        """Remove a child reference that is about to be garbage-collected."""
        del self._children[id(child_ref)]

    def _detach_children(self):
        """Remove all children and give them independent parent copies."""
        children = [val[0]() for val in self._children.values()]
        self._children.clear()
        for child in children:
            child._parent = SmartList(self)
            child._register()

    @inheritdoc
    def append(self, item):
        head = len(self)
        self[head:head] = [item]

    @inheritdoc
    def extend(self, item):
        head = len(self)
        self[head:head] = item

    @inheritdoc
    def insert(self, index, item):
        self[index:index] = [item]

    @inheritdoc
    def pop(self, index=None):
        if index is None:
            index = len(self) - 1
        item = self[index]
        del self[index]
        return item

    @inheritdoc
    def remove(self, item):
        del self[self.index(item)]

    @inheritdoc
    def reverse(self):
        self._detach_children()
        super().reverse()

    @inheritdoc
    def sort(self, *, key=None, reverse=None):
        self._detach_children()
        kwargs = {}
        if key is not None:
            kwargs["key"] = key
        if reverse is not None:
            kwargs["reverse"] = reverse
        super().sort(**kwargs)
