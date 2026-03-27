"""
blend_diff.py — Wizualny diff między dwiema wersjami sceny Blendera.

Tworzy scenę "DIFF" z kolorowymi krawędziami:
  szary  — bez zmian
  zielony — nowa pozycja (aktualna wersja)
  czerwony — stara pozycja (poprzednia wersja)

Użycie:
  Ustaw OLD_BLEND_PATH i uruchom skrypt z edytora skryptów Blendera
  lub przez MCP: execute_blender_code(open("tools/blend_diff.py").read())
"""

import bpy
import os

# ── Konfiguracja ────────────────────────────────────────────────
OLD_BLEND_PATH = r"C:\Users\localhost\AppData\Local\Temp\lozysko_old.blend"
TOLERANCE = 0.05        # mm — minimalna odległość uznawana za zmianę
USE_EVALUATED = False   # True = porównuj po modyfikatorach, False = base mesh
# ────────────────────────────────────────────────────────────────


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


def get_verts_edges(obj):
    if USE_EVALUATED:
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
        return (0, 0, 0)
    return tuple(sum(v[i] for v in verts) / n for i in range(3))


def avg_radius(verts, c):
    """Średnia odległość wierzchołków od centroidu — przybliżony 'rozmiar' obiektu."""
    if not verts:
        return 0.0
    return sum(((v[0]-c[0])**2 + (v[1]-c[1])**2 + (v[2]-c[2])**2)**0.5 for v in verts) / len(verts)


def match_objects(current, old, tolerance_centroid=1.0, tolerance_radius=2.0):
    """
    Dopasuj obiekty między wersjami po (vertex_count, centroid, avg_radius).
    Zwraca dict: current_name -> old_name (lub None jeśli brak dopasowania).
    """
    mapping = {}
    used_old = set()

    for cur_name, cur in current.items():
        best = None
        best_score = float('inf')
        cc = centroid(cur['verts'])
        cr = avg_radius(cur['verts'], cc)

        for old_name, prev in old.items():
            if old_name in used_old:
                continue
            if len(cur['verts']) != len(prev['verts']):
                continue
            oc = centroid(prev['verts'])
            or_ = avg_radius(prev['verts'], oc)
            centroid_dist = ((cc[0]-oc[0])**2 + (cc[1]-oc[1])**2 + (cc[2]-oc[2])**2) ** 0.5
            radius_diff = abs(cr - or_)
            if centroid_dist > tolerance_centroid or radius_diff > tolerance_radius:
                continue
            score = centroid_dist + radius_diff
            if score < best_score:
                best_score = score
                best = old_name

        if best:
            mapping[cur_name] = best
            used_old.add(best)
            if cur_name != best:
                print(f"  [MAPOWANIE] {cur_name} ↔ {best} (score={best_score:.3f})")
        else:
            mapping[cur_name] = None

    return mapping


def run_diff(old_blend_path=OLD_BLEND_PATH, tolerance=TOLERANCE):
    print(f"\n=== blend_diff ===")
    print(f"Stara wersja : {old_blend_path}")
    print(f"Tolerancja   : {tolerance} mm")
    print(f"Tryb         : {'evaluated (po modyfikatorach)' if USE_EVALUATED else 'base mesh'}\n")

    if not os.path.exists(old_blend_path):
        print(f"BŁĄD: Nie znaleziono pliku: {old_blend_path}")
        return None

    # Pobierz aktualną scenę (ignoruj scenę DIFF)
    source_scene = bpy.context.scene
    if source_scene.name == "DIFF":
        # Znajdź pierwszą nie-DIFF scenę
        source_scene = next((s for s in bpy.data.scenes if s.name != "DIFF"), None)
    if not source_scene:
        print("BŁĄD: Nie znaleziono sceny źródłowej")
        return None

    current = {}
    for obj in source_scene.objects:
        if obj.type == 'MESH':
            v, e = get_verts_edges(obj)
            current[obj.name] = {'verts': v, 'edges': e}

    # Załaduj starą wersję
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

    # Posprzątaj załadowane obiekty
    for obj in loaded:
        mesh = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)

    # Dopasuj obiekty (najpierw po nazwie, potem po strukturze)
    mapping = match_objects(current, old)

    # Materiały
    mat_unchanged = get_or_create_mat("unchanged", (0.35, 0.35, 0.35, 1.0))
    mat_new       = get_or_create_mat("new",       (0.05, 0.75, 0.15, 1.0))
    mat_old       = get_or_create_mat("old",       (0.85, 0.05, 0.05, 1.0))

    # Scena DIFF
    diff_scene = bpy.data.scenes.get("DIFF")
    if diff_scene:
        for o in list(diff_scene.collection.objects):
            diff_scene.collection.objects.unlink(o)
    else:
        diff_scene = bpy.data.scenes.new("DIFF")

    stats = {'unchanged': 0, 'changed': 0, 'new': 0, 'removed': 0, 'topology': 0}

    for cur_name, cur in current.items():
        old_name = mapping.get(cur_name)

        if old_name is None:
            print(f"  [NOWY]    {cur_name}")
            make_edge_obj(f"{cur_name}_new", cur['verts'], cur['edges'], diff_scene, mat_new)
            stats['new'] += 1
            continue

        prev = old[old_name]

        if len(cur['verts']) != len(prev['verts']):
            print(f"  [TOPOL.]  {cur_name}: {len(prev['verts'])}v → {len(cur['verts'])}v")
            make_edge_obj(f"{cur_name}_old", prev['verts'], prev['edges'], diff_scene, mat_old)
            make_edge_obj(f"{cur_name}_new", cur['verts'],  cur['edges'],  diff_scene, mat_new)
            stats['topology'] += 1
            continue

        # Znajdź przesunięte wierzchołki
        moved = {
            i for i, (cv, ov) in enumerate(zip(cur['verts'], prev['verts']))
            if ((cv[0]-ov[0])**2 + (cv[1]-ov[1])**2 + (cv[2]-ov[2])**2) ** 0.5 > tolerance
        }

        if not moved:
            print(f"  [OK]      {cur_name}")
            make_edge_obj(f"{cur_name}_unchanged", cur['verts'], cur['edges'], diff_scene, mat_unchanged)
            stats['unchanged'] += 1
            continue

        print(f"  [ZMIANA]  {cur_name}: {len(moved)} wierzchołków przesuniętych")
        stats['changed'] += 1

        unchanged_e = [e for e in cur['edges'] if e[0] not in moved and e[1] not in moved]
        changed_e   = [e for e in cur['edges'] if e[0] in moved     or  e[1] in moved]

        if unchanged_e:
            make_edge_obj(f"{cur_name}_unchanged", cur['verts'], unchanged_e, diff_scene, mat_unchanged)
        if changed_e:
            make_edge_obj(f"{cur_name}_new", cur['verts'],  changed_e, diff_scene, mat_new)
            make_edge_obj(f"{cur_name}_old", prev['verts'], changed_e, diff_scene, mat_old)

    matched_old = set(v for v in mapping.values() if v)
    for old_name in old:
        if old_name not in matched_old:
            print(f"  [USUNIĘTY] {old_name}")
            make_edge_obj(f"{old_name}_removed", old[old_name]['verts'], old[old_name]['edges'], diff_scene, mat_old)
            stats['removed'] += 1

    print(f"\nPodsumowanie:")
    print(f"  bez zmian : {stats['unchanged']}")
    print(f"  zmienione : {stats['changed']}")
    print(f"  nowe      : {stats['new']}")
    print(f"  usunięte  : {stats['removed']}")
    print(f"  topologia : {stats['topology']}")

    # Przełącz na scenę DIFF i ustaw widok
    bpy.context.window.scene = diff_scene
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            for space in area.spaces:
                if space.type == 'VIEW_3D':
                    space.shading.type = 'SOLID'
                    space.shading.color_type = 'MATERIAL'
                    space.overlay.show_wireframes = True
                    space.overlay.wireframe_threshold = 1.0
            for region in area.regions:
                if region.type == 'WINDOW':
                    with bpy.context.temp_override(area=area, region=region):
                        bpy.ops.view3d.view_all(center=True)
                        bpy.ops.view3d.view_axis(type='TOP')
                    break
            break

    print(f"\nGotowe — otwarto scenę DIFF")
    return diff_scene


run_diff()
