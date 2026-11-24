/// <reference path="../pb_data/types.d.ts" />
migrate((db) => {
  const dao = new Dao(db)
  const collection = dao.findCollectionByNameOrId("x9p4waw6rg6gtck")

  collection.schema.addField(new SchemaField({
    "system": false,
    "id": "alrtresv",
    "name": "resolved",
    "type": "bool",
    "required": false,
    "presentable": false,
    "unique": false,
    "options": {}
  }))

  collection.schema.addField(new SchemaField({
    "system": false,
    "id": "alrtrvat",
    "name": "resolvedAt",
    "type": "number",
    "required": false,
    "presentable": false,
    "unique": false,
    "options": { "min": null, "max": null, "noDecimal": false }
  }))

  collection.schema.addField(new SchemaField({
    "system": false,
    "id": "alrtrvby",
    "name": "resolvedBy",
    "type": "text",
    "required": false,
    "presentable": false,
    "unique": false,
    "options": { "min": null, "max": null, "pattern": "" }
  }))

  collection.schema.addField(new SchemaField({
    "system": false,
    "id": "alrtnote",
    "name": "notes",
    "type": "text",
    "required": false,
    "presentable": false,
    "unique": false,
    "options": { "min": null, "max": null, "pattern": "" }
  }))

  return dao.saveCollection(collection)
}, (db) => {
  const dao = new Dao(db)
  const collection = dao.findCollectionByNameOrId("x9p4waw6rg6gtck")

  collection.schema.removeField("alrtresv")
  collection.schema.removeField("alrtrvat")
  collection.schema.removeField("alrtrvby")
  collection.schema.removeField("alrtnote")

  return dao.saveCollection(collection)
})
