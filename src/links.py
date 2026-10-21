# Links between RigWeaver's objects (a proxy mesh to its armature, a generated
# rig to its mesh), kept in custom properties as object references, so they
# survive renames

from typing import Optional

import bpy

# Custom property on a proxy mesh: the armature it was generated from
PROXY_SOURCE = "rig_weaver_source"
# Custom property on a generated rig: the mesh it was generated from
RIG_SOURCE = "rig_weaver_source_mesh"


def set_link(obj: bpy.types.Object, key: str, target: bpy.types.Object) -> None:
    """
    Store a link from one object to another.

    Parameters
    ----------
    obj : bpy.types.Object
        The object that holds the link.
    key : str
        The custom property name, :data:`PROXY_SOURCE` or :data:`RIG_SOURCE`.
    target : bpy.types.Object
        The linked object; stored as a reference, so renaming it keeps the link.
    """
    obj[key] = target


def get_link(obj: bpy.types.Object, key: str) -> Optional[bpy.types.Object]:
    """
    Read a link without changing anything, so it is safe in ``poll``.

    Parameters
    ----------
    obj : bpy.types.Object
        The object that holds the link.
    key : str
        The custom property name, :data:`PROXY_SOURCE` or :data:`RIG_SOURCE`.

    Returns
    -------
    bpy.types.Object or None
        The linked object. A link written by an older RigWeaver is an object
        name; it is looked up by name. None when there is no link or the
        object is gone.
    """
    value = obj.get(key)
    if isinstance(value, bpy.types.Object):
        return value
    if isinstance(value, str):
        return bpy.data.objects.get(value)
    return None


def linked_objects(target: bpy.types.Object, key: str, obj_type: str) -> list:
    """
    Find the objects of one type that link to ``target``.

    Parameters
    ----------
    target : bpy.types.Object
        The object the links point at.
    key : str
        The custom property name, :data:`PROXY_SOURCE` or :data:`RIG_SOURCE`.
    obj_type : str
        The type of the linking objects, e.g. ``'MESH'`` or ``'ARMATURE'``.

    Returns
    -------
    list of bpy.types.Object
        The linking objects, in ``bpy.data.objects`` order.
    """
    return [o for o in bpy.data.objects
            if o.type == obj_type and get_link(o, key) == target]
