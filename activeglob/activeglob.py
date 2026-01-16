from typing import Generator, Optional, Literal, Pattern

from os import listdir
from os.path import sep, abspath, isabs, join as joinpath, exists, normpath
from fnmatch import translate

from inotify.adapters import Inotify, TerminalEventException
from inotify.constants import IN_CREATE, IN_DELETE, IN_DELETE_SELF, IN_MODIFY, IN_MOVED_FROM, IN_MOVED_TO, IN_MOVE_SELF
from inotify.calls import InotifyError
from select import poll, POLLIN
from enum import Enum

import re

__all__ = (
    'activeglob',
)

if sep == '\\':
    def parse_path(path: str) -> tuple[bool, list[str]]:
        raise NotImplementedError('Windows is not supported')

elif sep == '/':
    def parse_path(path: str) -> tuple[bool, list[str]]:
        if not path:
            raise ValueError('path cannot be empty')

        isabs = path.startswith('/')
        hasdot = False
        items: list[str] = []

        for item in path.strip('/').split('/'):
            match item:
                case '..':
                    if items:
                        items.pop()

                case '.':
                    hasdot = True

                case '':
                    pass

                case _:
                    items.append(item)

        if isabs:
            items.insert(0, '/')

        if hasdot and not items:
            items.append('.')

        if not items:
            raise ValueError(f'illegal path: {path!r}')

        return isabs, items
else:
    def parse_path(path: str) -> tuple[bool, list[str]]:
        raise NotImplementedError('platform not supported')

class SegmentType(Enum):
    STATIC    = 0
    PATTERN   = 1
    RECURSIVE = 2

type Segment = (
    tuple[Literal[SegmentType.RECURSIVE], None] |
    tuple[Literal[SegmentType.PATTERN], Pattern[str]] |
    tuple[Literal[SegmentType.STATIC], str]
)

def parse_segment(seg: str) -> Segment:
    if seg == '**':
        return (SegmentType.RECURSIVE, None)

    pattern = translate(seg)

    if pattern == seg:
        return (SegmentType.STATIC, seg)

    return (SegmentType.PATTERN, re.compile(pattern))

def activeglob(pattern: str, root_dir: Optional[str] = None, stopfd: Optional[int] = None) -> Generator[str]:
    isabs, items = parse_path(pattern)
    segs: list[Segment]

    if isabs:
        segs = []
    else:
        root_dir = abspath(root_dir or '.')
        _, root_items = parse_path(root_dir)
        segs = [(SegmentType.STATIC, item) for item in root_items]

    segs.extend(parse_segment(item) for item in items)

    inotify = Inotify()
    listeners: dict[str, int] = {}

    seg0 = segs.pop(0)
    assert seg0[0] == SegmentType.STATIC

    paths = [seg0[1]]

    for seg_index, seg in enumerate(segs):
        new_paths: list[str] = []
        for parent in paths:
            need_listen = False
            match seg:
                case (SegmentType.STATIC, name):
                    child = joinpath(parent, name)
                    if exists(child):
                        new_paths.append(child)
                    else:
                        need_listen = True

                case (SegmentType.PATTERN, pat):
                    match = pat.match
                    need_listen = True
                    try:
                        new_paths.extend(joinpath(parent, name) for name in listdir(parent) if match(name))
                    except (FileNotFoundError, NotADirectoryError):
                        pass

                case (SegmentType.RECURSIVE, _):
                    raise NotImplementedError('recursive patterns are not yet implemented')

            if need_listen:
                inotify.add_watch(parent, IN_DELETE_SELF | IN_MOVE_SELF | IN_CREATE | IN_DELETE | IN_MOVED_TO | IN_MOVED_FROM)
                listeners[normpath(parent)] = seg_index

        paths = new_paths

    yield from paths

    while True:
        if stopfd is not None:
            poller = poll()
            poller.register(stopfd, POLLIN)
            # why is there no official way to get that file discriptor!?
            poller.register(inotify._Inotify__inotify_fd, POLLIN) # type: ignore
            pevents = poller.poll()
            if not pevents:
                return

            if any(fd == stopfd for fd, _pevent in pevents):
                return

        for event in inotify.event_gen():
            if event is None:
                continue

            header, type_names, event_path, event_filename = event
            mask = header.mask

            if IN_DELETE_SELF & mask:
                ... # TODO: start listen on parent?
            # TODO

            raise NotImplementedError



