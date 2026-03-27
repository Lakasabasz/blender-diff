bl_info = {
    "name": "Blend Diff",
    "author": "flywheel-blender",
    "version": (1, 0, 0),
    "blender": (4, 0, 0),
    "location": "View3D > N Panel > Diff",
    "description": "Wizualny diff między dwiema wersjami sceny Blendera",
    "category": "3D View",
}

import bpy
import os
from bpy.props import StringProperty, FloatProperty, BoolProperty
from bpy.types import Panel, Operator, PropertyGroup


# ── Logika diffu ─────────────────────────────────────────────────

def get_or_create_mat(name, color):
    key = f"_diff_{name}"
    mat = bpy.data.materials.get(key) or bpy.data.materials.new(key)
    mat.use_nodes = False
    mat.diffuse_color = color
    mat.roughness = 0.9
    return mat


def make_edge_obj(name, verts, edges, scene, mat):
    old = bpy.data.objects.get(name)
    if old:
        bpy.data.objects.remove(old, do_unlink=True)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(list(verts), list(edges), [])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    if mat:
        obj.data.materials.append(mat)
        obj.color = mat.diffuse_color
    return obj


def get_verts_edges(obj, use_evaluated=False):
    if use_evaluated:
        depsgraph = bpy.context.evaluated_depsgraph_get()
        eval_obj = obj.evaluated_get(depsgraph)
        m = eval_obj.to_mesh()
        verts = [tuple(v.co) for v in m.vertices]
        edges = list(m.edge_keys)
        eval_obj.to_mesh_clear()
    else:
        verts = [tuple(v.co) for v in obj.data.vertices]
        edges = list(obj.data.edge_keys)
    return verts, edges


def centroid(verts):
    n = len(verts)
    if n == 0:
        return (0.0, 0.0, 0.0)
    return tuple(sum(v[i] for v in verts) / n for i in range(3))


def match_objects(current, old):
    mapping = {}
    used_old = set()
    for cur_name, cur in current.items():
        best, best_dist = None, float('inf')
        cc = centroid(cur['verts'])
        for old_name, prev in old.items():
            if old_name in used_old or len(cur['verts']) != len(prev['verts']):
                continue
            oc = centroid(prev['verts'])
            d = sum((cc[i]-oc[i])**2 for i in range(3)) ** 0.5
            if d < best_dist:
                best_dist, best = d, old_name
        if best and best_dist <= 1.0:
            mapping[cur_name] = best
            used_old.add(best)
        else:
            mapping[cur_name] = None
    return mapping


def run_diff(old_blend_path, tolerance=0.05, use_evaluated=False):
    if not os.path.exists(old_blend_path):
        return False, f"Nie znaleziono pliku: {old_blend_path}"

    # Źródłowa scena (nie DIFF)
    source_scene = bpy.context.scene
    if source_scene.name == "DIFF":
        source_scene = next((s for s in bpy.data.scenes if s.name != "DIFF"), None)
    if not source_scene:
        return False, "Nie znaleziono sceny źródłowej"

    # Aktualne meshe
    current = {}
    for obj in source_scene.objects:
        if obj.type == 'MESH':
            v, e = get_verts_edges(obj, use_evaluated)
            current[obj.name] = {'verts': v, 'edges': e}

    # Stara wersja
    old = {}
    with bpy.data.libraries.load(old_blend_path, link=False) as (src, dst):
        dst.objects = list(src.objects)

    loaded = []
    for obj in dst.objects:
        if obj and obj.type == 'MESH':
            old[obj.name] = {
                'verts': [tuple(v.co) for v in obj.data.vertices],
                'edges': list(obj.data.edge_keys),
            }
            loaded.append(obj)

    for obj in loaded:
        mesh = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)

    mapping = match_objects(current, old)

    mat_unchanged = get_or_create_mat("unchanged", (0.35, 0.35, 0.35, 1.0))
    mat_new       = get_or_create_mat("new",       (0.05, 0.75, 0.15, 1.0))
    mat_old       = get_or_create_mat("old",       (0.85, 0.05, 0.05, 1.0))

    diff_scene = bpy.data.scenes.get("DIFF")
    if diff_scene:
        for o in list(diff_scene.collection.objects):
            diff_scene.collection.objects.unlink(o)
    else:
        diff_scene = bpy.data.scenes.new("DIFF")

    stats = {'unchanged': 0, 'changed': 0, 'new': 0, 'removed': 0}

    for cur_name, cur in current.items():
        old_name = mapping.get(cur_name)

        if old_name is None:
            make_edge_obj(f"{cur_name}_new", cur['verts'], cur['edges'], diff_scene, mat_new)
            stats['new'] += 1
            continue

        prev = old[old_name]

        if len(cur['verts']) != len(prev['verts']):
            make_edge_obj(f"{cur_name}_old", prev['verts'], prev['edges'], diff_scene, mat_old)
            make_edge_obj(f"{cur_name}_new", cur['verts'],  cur['edges'],  diff_scene, mat_new)
            stats['changed'] += 1
            continue

        moved = {
            i for i, (cv, ov) in enumerate(zip(cur['verts'], prev['verts']))
            if sum((cv[j]-ov[j])**2 for j in range(3)) ** 0.5 > tolerance
        }

        if not moved:
            make_edge_obj(f"{cur_name}_unchanged", cur['verts'], cur['edges'], diff_scene, mat_unchanged)
            stats['unchanged'] += 1
        else:
            unchanged_e = [e for e in cur['edges'] if e[0] not in moved and e[1] not in moved]
            changed_e   = [e for e in cur['edges'] if e[0] in moved     or  e[1] in moved]
            if unchanged_e:
                make_edge_obj(f"{cur_name}_unchanged", cur['verts'], unchanged_e, diff_scene, mat_unchanged)
            if changed_e:
                make_edge_obj(f"{cur_name}_new", cur['verts'],  changed_e, diff_scene, mat_new)
                make_edge_obj(f"{cur_name}_old", prev['verts'], changed_e, diff_scene, mat_old)
            stats['changed'] += 1

    matched_old = {v for v in mapping.values() if v}
    for old_name in old:
        if old_name not in matched_old:
            make_edge_obj(f"{old_name}_removed", old[old_name]['verts'], old[old_name]['edges'], diff_scene, mat_old)
            stats['removed'] += 1

    # Ustaw widok DIFF
    bpy.context.window.scene = diff_scene
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            for space in area.spaces:
                if space.type == 'VIEW_3D':
                    space.shading.type = 'WIREFRAME'
                    space.shading.wireframe_color_type = 'OBJECT'
            for region in area.regions:
                if region.type == 'WINDOW':
                    with bpy.context.temp_override(area=area, region=region):
                        bpy.ops.view3d.view_all(center=True)
                        bpy.ops.view3d.view_axis(type='TOP')
                    break
            break

    msg = f"Gotowe — zmienione: {stats['changed']}, bez zmian: {stats['unchanged']}, nowe: {stats['new']}, usunięte: {stats['removed']}"
    return True, msg


# ── Properties ───────────────────────────────────────────────────

# Cache dla EnumProperty — musi być w module żeby Blender nie robił GC na stringach
_git_commits_cache = [('NONE', '— wybierz commit —', '')]


def get_git_commits(self, context):
    import subprocess
    global _git_commits_cache
    blend_path = bpy.data.filepath
    if not blend_path:
        _git_commits_cache = [('NONE', '— brak pliku —', '')]
        return _git_commits_cache
    project_dir = os.path.dirname(blend_path)
    blend_name = os.path.basename(blend_path)
    try:
        r = subprocess.run(
            ["git", "log", "--oneline", "-15", "--", blend_name],
            cwd=project_dir, capture_output=True, timeout=3,
        )
        raw = r.stdout.decode('utf-8', errors='replace').strip()
        lines = [l for l in raw.split('\n') if l]
        if not lines:
            _git_commits_cache = [('NONE', '— brak historii —', '')]
            return _git_commits_cache
        items = []
        for line in lines:
            h, *rest = line.split(' ', 1)
            label = f"{h[:7]}  {rest[0]}" if rest else h[:7]
            items.append((h, label, h))
        _git_commits_cache = items
        return _git_commits_cache
    except Exception as e:
        _git_commits_cache = [('NONE', f'błąd: {e}', '')]
        return _git_commits_cache


class BlendDiffProperties(PropertyGroup):
    git_commit: bpy.props.EnumProperty(
        name="Commit",
        description="Wybierz commit z historii gita",
        items=get_git_commits,
    )
    git_ref: StringProperty(
        name="Lub wpisz ref",
        description="Dowolny git ref: hash, HEAD~2, nazwa brancha…",
        default="HEAD~1",
    )
    tolerance: FloatProperty(
        name="Tolerancja (mm)",
        description="Minimalna odległość uznawana za zmianę",
        default=0.05,
        min=0.0001,
        max=10.0,
        precision=3,
    )
    use_evaluated: BoolProperty(
        name="Po modyfikatorach",
        description="Porównuj siatki po zastosowaniu modyfikatorów",
        default=False,
    )


# ── Operatory ────────────────────────────────────────────────────

class BLENDDIFF_OT_run(Operator):
    bl_idname = "blend_diff.run"
    bl_label = "Uruchom Diff"
    bl_description = "Wyciągnij wybrany commit z gita i porównaj z aktualną sceną"

    def execute(self, context):
        import subprocess, tempfile
        props = context.scene.blend_diff

        blend_path = bpy.data.filepath
        if not blend_path:
            self.report({'ERROR'}, "Plik nie jest zapisany na dysku")
            return {'CANCELLED'}

        # Użyj dropdown jeśli wybrany, inaczej pole tekstowe
        ref = props.git_ref.strip()
        if props.git_commit and props.git_commit != 'NONE':
            ref = props.git_commit

        project_dir = os.path.dirname(blend_path)
        blend_name  = os.path.basename(blend_path)
        tmp_path = os.path.join(tempfile.gettempdir(), f"_diff_{ref[:8]}_{blend_name}")

        try:
            r = subprocess.run(
                ["git", "show", f"{ref}:{blend_name}"],
                cwd=project_dir, capture_output=True, timeout=10,
            )
            if r.returncode != 0:
                self.report({'ERROR'}, f"git show [{ref}]: {r.stderr.decode().strip()}")
                return {'CANCELLED'}
            with open(tmp_path, 'wb') as f:
                f.write(r.stdout)
        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        ok, msg = run_diff(tmp_path, props.tolerance, props.use_evaluated)
        if ok:
            self.report({'INFO'}, f"[{ref[:12]}] {msg}")
        else:
            self.report({'ERROR'}, msg)
        return {'FINISHED'}


class BLENDDIFF_OT_switch_to_diff(Operator):
    bl_idname = "blend_diff.switch_to_diff"
    bl_label = "Pokaż DIFF"
    bl_description = "Przełącz na scenę DIFF"

    def execute(self, context):
        diff_scene = bpy.data.scenes.get("DIFF")
        if diff_scene:
            context.window.scene = diff_scene
        else:
            self.report({'WARNING'}, "Brak sceny DIFF — najpierw uruchom diff")
        return {'FINISHED'}


class BLENDDIFF_OT_switch_to_main(Operator):
    bl_idname = "blend_diff.switch_to_main"
    bl_label = "Wróć do sceny"
    bl_description = "Przełącz z powrotem na główną scenę"

    def execute(self, context):
        main = next((s for s in bpy.data.scenes if s.name != "DIFF"), None)
        if main:
            context.window.scene = main
        return {'FINISHED'}




# ── Panel ────────────────────────────────────────────────────────

class BLENDDIFF_PT_panel(Panel):
    bl_label = "Blend Diff"
    bl_idname = "BLENDDIFF_PT_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Diff"

    def draw(self, context):
        layout = self.layout
        props = context.scene.blend_diff
        is_diff_scene = context.scene.name == "DIFF"

        if is_diff_scene:
            layout.operator("blend_diff.switch_to_main", icon='LOOP_BACK')
            layout.separator()

        # Sekcja git
        col = layout.column(align=True)
        col.label(text="Commit z historii:")
        col.prop(props, "git_commit", text="")
        col.separator()
        col.label(text="Lub wpisz ref / hash:")
        col.prop(props, "git_ref", text="")

        layout.separator()
        col = layout.column(align=True)
        col.prop(props, "tolerance")
        col.prop(props, "use_evaluated")

        layout.separator()
        row = layout.row(align=True)
        row.scale_y = 1.5
        row.operator("blend_diff.run", icon='ZOOM_ALL')

        if bpy.data.scenes.get("DIFF") and not is_diff_scene:
            layout.operator("blend_diff.switch_to_diff", icon='SCENE')


# ── Rejestracja ──────────────────────────────────────────────────

classes = (
    BlendDiffProperties,
    BLENDDIFF_OT_run,
    BLENDDIFF_OT_switch_to_diff,
    BLENDDIFF_OT_switch_to_main,
    BLENDDIFF_PT_panel,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.blend_diff = bpy.props.PointerProperty(type=BlendDiffProperties)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    del bpy.types.Scene.blend_diff


if __name__ == "__main__":
    register()
