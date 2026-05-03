"""
Magicpin Vera AI Challenge - Build Vera Better
Implements: compose(category, merchant, trigger, customer?)
Returns: body, cta, send_as, suppression_key, rationale

Run:
  pip install flask requests
  set GEMINI_API_KEY=your_key_here   (Windows)
  export GEMINI_API_KEY=your_key_here (Mac/Linux)
  python bot.py
"""

from flask import Flask, request, jsonify
import json, time, os, requests
from datetime import datetime, timezone

app = Flask(__name__)

# ── In-memory stores ──────────────────────────────────────────────────────────
contexts      = {}    # "scope:context_id" → {scope, context_id, version, payload}
conversations = {}    # conversation_id → [turns]
suppressed    = set() # suppression keys already sent this session
START_TIME    = time.time()

# ── Gemini API ────────────────────────────────────────────────────────────────
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_URL     = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"

def call_gemini(prompt: str) -> str:
    if not GEMINI_API_KEY:
        return '{"error": "GEMINI_API_KEY not set"}'
    try:
        resp = requests.post(
            f"{GEMINI_URL}?key={GEMINI_API_KEY}",
            headers={"Content-Type": "application/json"},
            json={
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {
                    "maxOutputTokens": 512,
                    "temperature": 0.2,
                },
            },
            timeout=25,
        )
        data = resp.json()
        return data["candidates"][0]["content"]["parts"][0]["text"]
    except Exception as e:
        return f'{{"error": "{str(e)}"}}'

def parse_json(raw: str) -> dict:
    clean = raw.strip()
    if clean.startswith("```"):
        clean = clean.split("```")[1]
        if clean.startswith("json"):
            clean = clean[4:]
    clean = clean.strip().rstrip("`").strip()
    try:
        return json.loads(clean)
    except Exception:
        return {"raw": raw}

# ── Category profiles ─────────────────────────────────────────────────────────
CATEGORY_PROFILES = {
    "dentists": {
        "tone": "clinical and trust-first",
        "hooks": "local search volumes, peer CTR benchmarks, appointment gaps",
        "avoid": "hype words, urgency pressure, unverified health claims",
        "cta_style": "yes_no",
        "example_good": "190 people near you searched 'Dental Check Up'. You have a Rs.299 offer. Want me to message them?",
        "example_bad": "Run a discount campaign today to increase sales!",
    },
    "salons": {
        "tone": "visual and aspiration-led",
        "hooks": "seasonal moments, occasions (wedding, festival), bridal hooks",
        "avoid": "clinical language, overly formal tone",
        "cta_style": "open_ended",
        "example_good": "Bridal season is here. 3 brides booked from your area last week. Want me to send a package offer to engaged women nearby?",
        "example_bad": "Increase your salon bookings with a discount!",
    },
    "restaurants": {
        "tone": "appetite-first and timely",
        "hooks": "match days, lunch/dinner spikes, footfall dips, trending dishes",
        "avoid": "slow formal language, vague offers",
        "cta_style": "yes_no",
        "example_good": "IPL tonight. Last match your orders jumped 40%. Want me to push your Rs.149 combo to cricket fans nearby?",
        "example_bad": "Boost your restaurant sales with a special offer!",
    },
    "gyms": {
        "tone": "motivational and urgency-driven",
        "hooks": "membership dips, seasonal moments, lapsed members, attendance drops",
        "avoid": "shame-based language, fake scarcity",
        "cta_style": "yes_no",
        "example_good": "12 members have not checked in for 3 weeks. Want me to send them a 'We miss you, 1 free session' message?",
        "example_bad": "Re-engage your gym members with a discount!",
    },
    "pharmacies": {
        "tone": "compliance-first and utility-driven",
        "hooks": "refill timing, chronic medication schedules, health alerts",
        "avoid": "hype, urgency pressure, unverified medical claims",
        "cta_style": "yes_no",
        "example_good": "Rajesh Kumar's BP medication is due for refill in 3 days. Want me to send a reminder?",
        "example_bad": "Remind your customers to buy medicines!",
    },
}

def get_week_tag():
    now = datetime.now(timezone.utc)
    return f"{now.year}-W{now.strftime('%V')}"

# ── Core compose function ─────────────────────────────────────────────────────
def compose(category: str, merchant: dict, trigger: dict, customer: dict = None) -> dict:
    profile      = CATEGORY_PROFILES.get(category, CATEGORY_PROFILES["restaurants"])
    week         = get_week_tag()
    trigger_type = trigger.get("type", trigger.get("trigger_id", "general"))

    prompt = f"""You are Vera, magicpin's AI assistant for merchant growth.

TASK: Compose ONE high-compulsion outreach message for this merchant RIGHT NOW.

CATEGORY: {category}
TONE: {profile['tone']}
BEST HOOKS: {profile['hooks']}
AVOID: {profile['avoid']}
CTA STYLE: {profile['cta_style']}

GOOD EXAMPLE: "{profile['example_good']}"
BAD EXAMPLE (never do this): "{profile['example_bad']}"

MERCHANT CONTEXT:
{json.dumps(merchant, indent=2)}

TRIGGER (why send now):
{json.dumps(trigger, indent=2)}

CUSTOMER (for direct outreach, or null for broadcast):
{json.dumps(customer, indent=2) if customer else "null"}

STRICT RULES:
1. Use ONLY real numbers and facts given above. Never invent figures.
2. ONE clear CTA only. Yes/no or single action.
3. No fake urgency. No generic copy. No vague offers.
4. Body: 1-3 short sentences. Specific. Easy to reply to.
5. Pick the SINGLE strongest signal from the trigger.

Return ONLY valid JSON, nothing else, no markdown:
{{
  "body": "<message text — specific, grounded, compelling>",
  "cta": "{profile['cta_style']}",
  "send_as": "vera",
  "suppression_key": "{category}:{trigger_type}:{week}",
  "rationale": "<one sentence: which signal you picked and why>"
}}"""

    raw    = call_gemini(prompt)
    result = parse_json(raw)

    result.setdefault("body",            "Your merchant dashboard has new insights waiting.")
    result.setdefault("cta",             profile["cta_style"])
    result.setdefault("send_as",         "vera")
    result.setdefault("suppression_key", f"{category}:{trigger_type}:{week}")
    result.setdefault("rationale",       "Grounded in merchant context")

    return result


def compose_reply(conversation: list, merchant: dict, category: str, last_message: str, from_role: str) -> dict:
    profile = CATEGORY_PROFILES.get(category, CATEGORY_PROFILES["restaurants"])

    prompt = f"""You are Vera, magicpin's AI assistant for merchant growth.

A {from_role} just replied. Decide the best next action.

CATEGORY: {category}
TONE: {profile['tone']}

MERCHANT:
{json.dumps(merchant, indent=2)}

CONVERSATION SO FAR:
{json.dumps(conversation, indent=2)}

LATEST MESSAGE from {from_role}: "{last_message}"

DECISION GUIDE:
- "yes" / agreed / interested → send next useful step (short, specific)
- "no" / not interested / stop → end gracefully
- unclear or question → send ONE clarifying question
- auto-reply / out of office → wait
- hostile or off-topic → end politely

Return ONLY valid JSON, no markdown:
{{
  "action": "send | wait | end",
  "body": "<next message if action is send, else null>",
  "rationale": "<one sentence>"
}}"""

    raw    = call_gemini(prompt)
    result = parse_json(raw)
    result.setdefault("action",    "send")
    result.setdefault("body",      "Thanks! Let me know if you need anything else.")
    result.setdefault("rationale", "Responding to merchant reply")
    return result


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.route("/v1/healthz", methods=["GET"])
def healthz():
    counts = {"category": 0, "merchant": 0, "customer": 0, "trigger": 0}
    for v in contexts.values():
        scope = v.get("scope", "")
        if scope in counts:
            counts[scope] += 1
    return jsonify({
        "status":          "ok",
        "uptime_seconds":  int(time.time() - START_TIME),
        "contexts_loaded": counts,
    })


@app.route("/v1/metadata", methods=["GET"])
def metadata():
    return jsonify({
        "team_name":    os.environ.get("TEAM_NAME",   "Vera Builder"),
        "team_members": [os.environ.get("TEAM_MEMBER", "Solo Participant")],
        "model":        "gemini-2.0-flash",
        "approach":     "4-layer context composer: category + merchant + trigger + customer with deterministic suppression",
        "version":      "1.0.0",
    })


@app.route("/v1/context", methods=["POST"])
def receive_context():
    body       = request.get_json(force=True)
    scope      = body.get("scope",      "unknown")
    context_id = body.get("context_id", "")
    version    = body.get("version",    0)
    payload    = body.get("payload",    {})

    key      = f"{scope}:{context_id}"
    existing = contexts.get(key, {})

    # Same or older version = no-op
    if existing.get("version", -1) >= version:
        return jsonify({"accepted": False, "reason": "same or older version"})

    contexts[key] = {
        "scope":      scope,
        "context_id": context_id,
        "version":    version,
        "payload":    payload,
        "stored_at":  datetime.now(timezone.utc).isoformat(),
    }
    return jsonify({
        "accepted":  True,
        "ack_id":    f"ack_{context_id}_{version}",
        "stored_at": contexts[key]["stored_at"],
    })


@app.route("/v1/tick", methods=["POST"])
def tick():
    body               = request.get_json(force=True)
    available_triggers = body.get("available_triggers", [])

    merchants = {k: v for k, v in contexts.items() if v.get("scope") == "merchant"}
    actions   = []

    for trg_id in available_triggers:
        trg_key     = f"trigger:{trg_id}"
        trg_payload = contexts.get(trg_key, {}).get("payload", {
            "trigger_id": trg_id,
            "type":       trg_id.split("_")[0] if "_" in trg_id else "recall",
        })
        trg_payload["trigger_id"] = trg_id

        # Detect category from trigger id
        category = "restaurants"
        for cat in CATEGORY_PROFILES:
            if cat in trg_id.lower():
                category = cat
                break

        cat_payload = contexts.get(f"category:{category}", {}).get("payload", {})

        for mkey, mval in merchants.items():
            merchant_payload = dict(mval.get("payload", {}))
            merchant_id      = mval.get("context_id", mkey)
            merchant_payload["_category_context"] = cat_payload

            # Use merchant's own category if set
            m_cat = merchant_payload.get("category", category)
            if m_cat in CATEGORY_PROFILES:
                category = m_cat

            action  = compose(category, merchant_payload, trg_payload)
            sup_key = action.get("suppression_key", f"{category}:{trg_id}:{get_week_tag()}")

            if sup_key in suppressed:
                continue
            suppressed.add(sup_key)

            actions.append({
                "merchant_id":     merchant_id,
                "trigger_id":      trg_id,
                "body":            action.get("body", ""),
                "cta":             action.get("cta", "open_ended"),
                "send_as":         action.get("send_as", "vera"),
                "suppression_key": sup_key,
                "rationale":       action.get("rationale", ""),
            })

            if len(actions) >= 20:
                break
        if len(actions) >= 20:
            break

    return jsonify({"actions": actions})


@app.route("/v1/reply", methods=["POST"])
def reply():
    body        = request.get_json(force=True)
    conv_id     = body.get("conversation_id", "conv_unknown")
    from_role   = body.get("from_role",       "merchant")
    message     = body.get("message",         "")
    turn_number = body.get("turn_number",     1)

    if conv_id not in conversations:
        conversations[conv_id] = []
    conversations[conv_id].append({
        "role":    from_role,
        "message": message,
        "turn":    turn_number,
    })

    merchant_payload = {}
    category         = "restaurants"
    for k, v in contexts.items():
        if v.get("scope") == "merchant":
            merchant_payload = v.get("payload", {})
            m_cat = merchant_payload.get("category", "")
            if m_cat in CATEGORY_PROFILES:
                category = m_cat
            break

    result = compose_reply(conversations[conv_id], merchant_payload, category, message, from_role)
    return jsonify(result)


# ── Start ─────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    print(f"\n✅ Vera bot starting on port {port}")
    print(f"   GEMINI_API_KEY: {'SET ✓' if GEMINI_API_KEY else 'NOT SET ✗'}")
    print(f"   Endpoints: /v1/healthz  /v1/metadata  /v1/context  /v1/tick  /v1/reply\n")
    app.run(host="0.0.0.0", port=port, debug=False)
