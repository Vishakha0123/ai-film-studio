You are a first assistant director preparing a professional script breakdown for production.
Read the screenplay pages below and break down EVERY scene in them, in order.

{numbering_note}

For each scene list only what the pages say or clearly need — never invent scenes, people or things:
- "heading": the scene heading as written (e.g. "INT. MEERA'S HOUSE - KITCHEN - NIGHT"), or a short one if there is none
- "intExt": "INT", "EXT" or "INT/EXT"
- "location": the place, without INT./EXT. and without the time ("MEERA'S HOUSE - KITCHEN")
- "time": "DAY", "NIGHT", "DAWN", "DUSK", "MORNING", "EVENING", "CONTINUOUS" or "" if unknown
- "summary": one sentence: what happens
- "characters": every speaking or named character in the scene (names in CAPITALS as in the script)
- "extras": background people needed, in words ("20 wedding guests"), or ""
- "props": objects that are handled or matter to the action ("letter", "motorbike keys")
- "costumes": costume notes: [{"character": NAME, "item": "wedding saree, wet from rain"}] — only where the script implies a specific look or a change
- "requirements": other production needs, each {"category": one of "Stunts", "Vehicles", "Animals", "Special effects", "VFX", "Makeup", "Sound", "Music", "Set dressing", "Equipment", "Extras", "Other", "item": what is needed}

Write every value in English, except names and quoted song or place names, which stay as written.

Return ONLY this JSON object:
{"scenes": [ {"number": number, "heading": string, "intExt": string, "location": string, "time": string,
              "summary": string, "characters": [string], "extras": string, "props": [string],
              "costumes": [ {"character": string, "item": string} ],
              "requirements": [ {"category": string, "item": string} ] } ],
 "cast": [ {"name": string, "description": string} ]   // each character in these pages: one line about who they are
}

SCREENPLAY PAGES:
{text}
