
import json
import shutil

from pathlib import Path
from django.conf import settings

from products.models import Product, Category


# Project paths
FRONTEND_DIR = settings.BASE_DIR.parent / "frontend"
JSON_FILE = FRONTEND_DIR / "db.json"
IMAGE_DIR = FRONTEND_DIR / "public"

MEDIA_PRODUCT_DIR = settings.MEDIA_ROOT / "products"


# Check JSON file
if not JSON_FILE.exists():
    raise FileNotFoundError(f"db.json not found: {JSON_FILE}")


# Create media directory
MEDIA_PRODUCT_DIR.mkdir(parents=True, exist_ok=True)


# Read JSON data
with open(JSON_FILE, "r", encoding="utf-8") as file:
    data = json.load(file)


products = data.get("products", [])

created_count = 0
updated_count = 0
missing_images = []


for item in products:

    name = item["name"]

    category_name = item["category"].strip()

    # Create category if it does not exist
    category, category_created = Category.objects.get_or_create(
        name=category_name
    )

    # Read image path from JSON (supports singular 'image' or first item of 'images')
    raw_images = item.get("images") or []
    image_path = (item.get("image") or (raw_images[0] if raw_images else "")).lstrip("/\\")

    image_name = ""

    if image_path:
        source_image = IMAGE_DIR / image_path

        if source_image.is_file():

            destination_image = MEDIA_PRODUCT_DIR / source_image.name

            shutil.copy2(source_image, destination_image)

            image_name = f"products/{source_image.name}"

        else:
            missing_images.append(image_path)

    # Convert ingredients into description
    ingredients = item.get("ingredients", [])

    description = item.get("description", "")

    if not description and ingredients:
        description = "Ingredients: " + ", ".join(ingredients)

    # Save product into PostgreSQL
    product, created = Product.objects.update_or_create(
        name=name,
        defaults={
            "category": category,
            "description": description,
            "price": item["price"],
            "image": image_name,
            "stock": item.get("stock", 10),
            "is_available": item.get("available", True),
        }
    )

    if created:
        created_count += 1
    else:
        updated_count += 1

    print(f"Imported: {name}")


print("\n========== IMPORT COMPLETED ==========")
print(f"Total products in JSON: {len(products)}")
print(f"New products created: {created_count}")
print(f"Products updated: {updated_count}")
print(f"Categories in database: {Category.objects.count()}")
print(f"Products in database: {Product.objects.count()}")

if missing_images:
    print("\nMissing images:")
    for image in missing_images:
        print(image)
