import json
import os
import re

def escape_sql(text):
    if text is None:
        return "NULL"
    if isinstance(text, (int, float)):
        return str(text)
    if isinstance(text, bool):
        return "TRUE" if text else "FALSE"
    # Escape single quotes
    return "'" + str(text).replace("'", "''") + "'"

def slugify_simple(text):
    if not text: return ""
    text = text.lower()
    text = re.sub(r'[^a-z0-9]+', '-', text)
    return text.strip('-')

def generate_sql():
    # Detect the prefix
    files = [f for f in os.listdir('.') if f.endswith('_vehicles.json')]
    if not files:
        print("No scraped JSON files found.")
        return
    
    prefix = files[0].replace('_vehicles.json', '')
    vehicles_file = f"{prefix}_vehicles.json"
    images_file = f"{prefix}_vehicle_images.json"

    with open(vehicles_file, 'r', encoding='utf-8') as f:
        vehicles = json.load(f)
    
    with open(images_file, 'r', encoding='utf-8') as f:
        images = json.load(f)

    sql_output = []
    sql_output.append("-- Generated Seed File for " + prefix)
    sql_output.append("BEGIN;")

    # 1. Collect unique lookup values
    makes = sorted(list(set(v.get('make_name') for v in vehicles if v.get('make_name'))))
    models_pairs = sorted(list(set((v.get('make_name'), v.get('model_name')) for v in vehicles if v.get('make_name') and v.get('model_name'))))
    transmissions = sorted(list(set(v.get('transmission_name') for v in vehicles if v.get('transmission_name'))))
    fuel_types = sorted(list(set(v.get('fuel_type_name') for v in vehicles if v.get('fuel_type_name'))))
    body_types = sorted(list(set(v.get('body_type_name') for v in vehicles if v.get('body_type_name'))))
    drive_types = sorted(list(set(v.get('drive_type_name') for v in vehicles if v.get('drive_type_name'))))
    colors_ext = set(v.get('exterior_color_name') for v in vehicles if v.get('exterior_color_name'))
    colors_int = set(v.get('interior_color_name') for v in vehicles if v.get('interior_color_name'))
    colors = sorted(list(colors_ext | colors_int))

    # 2. Insert into lookup tables (ON CONFLICT DO NOTHING)
    sql_output.append("\n-- Seeding lookup tables")
    for m in makes:
        sql_output.append(f"INSERT INTO makes (name, slug) VALUES ({escape_sql(m)}, {escape_sql(slugify_simple(m))}) ON CONFLICT (name) DO NOTHING;")
    
    for make_name, model_name in models_pairs:
        make_id_sub = f"(SELECT id FROM makes WHERE name = {escape_sql(make_name)} LIMIT 1)"
        sql_output.append(f"INSERT INTO models (make_id, name, slug, year_from) VALUES ({make_id_sub}, {escape_sql(model_name)}, {escape_sql(slugify_simple(model_name))}, NULL) ON CONFLICT (make_id, name, year_from) DO NOTHING;")

    # ... transmissions, fuel_types, etc remain same ...
    for t in transmissions:
        sql_output.append(f"INSERT INTO transmissions (name, slug) VALUES ({escape_sql(t)}, {escape_sql(slugify_simple(t))}) ON CONFLICT (name) DO NOTHING;")
        
    for ft in fuel_types:
        sql_output.append(f"INSERT INTO fuel_types (name, slug) VALUES ({escape_sql(ft)}, {escape_sql(slugify_simple(ft))}) ON CONFLICT (name) DO NOTHING;")

    for bt in body_types:
        sql_output.append(f"INSERT INTO body_types (name, slug) VALUES ({escape_sql(bt)}, {escape_sql(slugify_simple(bt))}) ON CONFLICT (name) DO NOTHING;")

    for dt in drive_types:
        sql_output.append(f"INSERT INTO drive_types (name, slug) VALUES ({escape_sql(dt)}, {escape_sql(slugify_simple(dt))}) ON CONFLICT (name) DO NOTHING;")
        
    for c in colors:
        sql_output.append(f"INSERT INTO colors (name) VALUES ({escape_sql(c)}) ON CONFLICT (name) DO NOTHING;")

    # 3. Insert Vehicles
    sql_output.append("\n-- Seeding vehicles")
    for v in vehicles:
        # Resolve IDs via sub-selects
        make_id_sub = f"(SELECT id FROM makes WHERE name = {escape_sql(v.get('make_name'))} LIMIT 1)"
        model_id_sub = f"(SELECT id FROM models WHERE name = {escape_sql(v.get('model_name'))} AND make_id = {make_id_sub} LIMIT 1)" if v.get('model_name') else "NULL"
        trans_id_sub = f"(SELECT id FROM transmissions WHERE name = {escape_sql(v.get('transmission_name'))} LIMIT 1)" if v.get('transmission_name') else "NULL"
        fuel_id_sub = f"(SELECT id FROM fuel_types WHERE name = {escape_sql(v.get('fuel_type_name'))} LIMIT 1)" if v.get('fuel_type_name') else "NULL"
        body_id_sub = f"(SELECT id FROM body_types WHERE name = {escape_sql(v.get('body_type_name'))} LIMIT 1)" if v.get('body_type_name') else "NULL"
        drive_id_sub = f"(SELECT id FROM drive_types WHERE name = {escape_sql(v.get('drive_type_name'))} LIMIT 1)" if v.get('drive_type_name') else "NULL"
        ext_color_id_sub = f"(SELECT id FROM colors WHERE name = {escape_sql(v.get('exterior_color_name'))} LIMIT 1)" if v.get('exterior_color_name') else "NULL"
        int_color_id_sub = f"(SELECT id FROM colors WHERE name = {escape_sql(v.get('interior_color_name'))} LIMIT 1)" if v.get('interior_color_name') else "NULL"

        columns = [
            "id", "title", "slug", "make_id", "model_id", "year", "condition", "status", 
            "price", "price_negotiable", "mileage", "mileage_unit", "engine_size",
            "fuel_type_id", "transmission_id", "drive_type_id", "body_type_id", 
            "exterior_color_id", "interior_color_id", "description", "short_description", "specifications", 
            "location", "city", "created_at", "updated_at"
        ]
        
        values = [
            escape_sql(v['id']),
            escape_sql(v['title']),
            escape_sql(v['slug']),
            make_id_sub,
            model_id_sub,
            escape_sql(v['year']),
            escape_sql(v.get('condition', 'foreign_used')),
            escape_sql(v.get('status', 'draft')),
            escape_sql(v['price']),
            escape_sql(v.get('price_negotiable', True)),
            escape_sql(v.get('mileage')),
            escape_sql(v.get('mileage_unit', 'km')),
            escape_sql(v.get('engine_size')),
            fuel_id_sub,
            trans_id_sub,
            drive_id_sub,
            body_id_sub,
            ext_color_id_sub,
            int_color_id_sub,
            escape_sql(v.get('description', '')),
            escape_sql(v.get('short_description', '')),
            f"{escape_sql(json.dumps(v.get('specifications', {})))}::jsonb",
            escape_sql(v.get('city', 'Nairobi')), # location fallback
            escape_sql(v.get('city', 'Nairobi')), # city
            escape_sql(v.get('created_at')),
            escape_sql(v.get('updated_at', v.get('created_at')))
        ]

        sql_output.append(f"INSERT INTO vehicles ({', '.join(columns)}) VALUES ({', '.join(values)}) ON CONFLICT (slug) DO NOTHING;")

    # 4. Insert Images
    sql_output.append("\n-- Seeding vehicle images")
    for img in images:
        columns = ["id", "vehicle_id", "url", "is_primary", "display_order", "caption", "created_at"]
        values = [
            escape_sql(img['id']),
            escape_sql(img['vehicle_id']),
            escape_sql(img['url']),
            escape_sql(img['is_primary']),
            escape_sql(img['display_order']),
            escape_sql(img.get('caption')),
            escape_sql(img.get('created_at'))
        ]
        sql_output.append(f"INSERT INTO vehicle_images ({', '.join(columns)}) VALUES ({', '.join(values)}) ON CONFLICT (id) DO NOTHING;")

    sql_output.append("\nCOMMIT;")

    seed_file = f"{prefix}_seed.sql"
    with open(seed_file, 'w', encoding='utf-8') as f:
        f.write("\n".join(sql_output))
    
    print(f"Successfully generated {seed_file} with {len(vehicles)} vehicles and {len(images)} images.")

if __name__ == "__main__":
    generate_sql()
