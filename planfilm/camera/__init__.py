"""Shot lists and camera paths: where the camera stands, looks and moves, for every output.

The modules named in ``__all__`` are open to the other sections; ``planfilm.camera.blend``
places the camera inside Blender. The camera may ask building and landscape for the size of
things; it never calls lighting or editing.
"""

__all__ = [
    "cinematography",  # stills of a room: eye, lens, sun through the window
    "edit",  # the edited film's shot list and the pose of each frame
    "explore",  # the one-take tour with stops
    "film_shots",  # the finished film's own list and the trees in its way
    "showcase_camera",  # plan, build and house in one move
    "tour",  # the walking path and its checks
    "walk",  # build and walk in one take
]
