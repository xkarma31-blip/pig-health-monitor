/// <reference path="../pb_data/types.d.ts" />
// 2026-12-16 — persist the occupancy evidence that now authorises an alarm.
//
// Before this migration the thermal alarm was produced from a *relative*
// radiometry verdict: a zone 1.5 C above its own rolling baseline was labelled
// FEVER even when the absolute temperature was normal. Measured on the laptop
// PocketBase mirror (36,590 alerts, 2026-12-16):
//
//     THERMAL_EVIDENCE + FEVER      30,536 alerts in six days (~1 per 1.3
//                                   telemetry rows), spread over every hour of
//                                   the day, median centre 36-40 C
//     same frames scored by animal occupancy: 34 FEVER, 1 HYPERTHERMIA
//
// thermal_alarm_gate.py now makes the *animal peak* the alarm authority and
// demotes the radiometry verdict to `radiometryVerdict` for audit. These
// columns carry that decision into the database. PocketBase discards unknown
// payload keys silently, so without this migration every one of them would
// vanish with no error anywhere.
//
//   radiometryVerdict  text     the pipeline's own opinion (relative classifier)
//   occupancyState     text     OCCUPIED | EMPTY_PEN
//   animalPeakC        number   measured animal peak, 0 when the pen is empty
//   pigCount           number   animal-sized blobs found (0 = empty pen)
//   edgePeakC          number   hottest border pixel (sun-load evidence)
//   backgroundC        number   pen-interior median (drift/heat evidence)
//   sunLoad            bool     border >= background + 5 C
//
// animalPeakC and pigCount are the two fields that make a real pig temperature
// measurable: an alert that quotes a scene centre cannot be defended, an alert
// that quotes a blob peak can.
migrate((db) => {
  // By name, not id: the Pi and the laptop are separate PocketBase instances
  // and their collection ids were not guaranteed to match.
  const dao = new Dao(db)
  const collection = dao.findCollectionByNameOrId("telemetry")

  collection.schema.addField(new SchemaField({
    "system": false,
    "id": "radverdict1",
    "name": "radiometryVerdict",
    "type": "text",
    "required": false,
    "presentable": false,
    "unique": false,
    "options": { "min": null, "max": null, "pattern": "" }
  }))

  collection.schema.addField(new SchemaField({
    "system": false,
    "id": "occstate001",
    "name": "occupancyState",
    "type": "text",
    "required": false,
    "presentable": false,
    "unique": false,
    "options": { "min": null, "max": null, "pattern": "" }
  }))

  collection.schema.addField(new SchemaField({
    "system": false,
    "id": "animalpk001",
    "name": "animalPeakC",
    "type": "number",
    "required": false,
    "presentable": false,
    "unique": false,
    "options": { "min": null, "max": null, "noDecimal": false }
  }))

  collection.schema.addField(new SchemaField({
    "system": false,
    "id": "pigcount001",
    "name": "pigCount",
    "type": "number",
    "required": false,
    "presentable": false,
    "unique": false,
    "options": { "min": null, "max": null, "noDecimal": true }
  }))

  collection.schema.addField(new SchemaField({
    "system": false,
    "id": "edgepeak001",
    "name": "edgePeakC",
    "type": "number",
    "required": false,
    "presentable": false,
    "unique": false,
    "options": { "min": null, "max": null, "noDecimal": false }
  }))

  collection.schema.addField(new SchemaField({
    "system": false,
    "id": "backgrnd001",
    "name": "backgroundC",
    "type": "number",
    "required": false,
    "presentable": false,
    "unique": false,
    "options": { "min": null, "max": null, "noDecimal": false }
  }))

  collection.schema.addField(new SchemaField({
    "system": false,
    "id": "sunload0001",
    "name": "sunLoad",
    "type": "bool",
    "required": false,
    "presentable": false,
    "unique": false,
    "options": {}
  }))

  return dao.saveCollection(collection)
}, (db) => {
  const dao = new Dao(db)
  const collection = dao.findCollectionByNameOrId("telemetry")

  collection.schema.removeField("radverdict1")
  collection.schema.removeField("occstate001")
  collection.schema.removeField("animalpk001")
  collection.schema.removeField("pigcount001")
  collection.schema.removeField("edgepeak001")
  collection.schema.removeField("backgrnd001")
  collection.schema.removeField("sunload0001")

  return dao.saveCollection(collection)
})
