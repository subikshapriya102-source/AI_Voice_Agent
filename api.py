from typing import Optional
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from backend import (
    get_customer, get_customers, save_customer,
    start_interaction, finish_interaction, process_customer_message
)

api = FastAPI(title="AI-Powered Conversational Workflow API", version="1.0.0")


class CustomerRequest(BaseModel):
    name: Optional[str] = None
    dob: Optional[str] = None
    requirement: Optional[str] = None
    budget: Optional[str] = None
    interest: Optional[str] = None
    callback_time: Optional[str] = None
    preferred_language: Optional[str] = "English"


class ChatRequest(BaseModel):
    customer_id: int
    message: str = Field(min_length=1, max_length=5000)


@api.get("/api/health")
def health():
    return {"status": "running", "application": "AI Conversational Workflow Engine"}


@api.get("/api/customers")
def customers():
    return get_customers()


@api.get("/api/customers/{customer_id}")
def customer(customer_id: int):
    item = get_customer(customer_id)
    if not item:
        raise HTTPException(status_code=404, detail="Customer not found")
    return item


@api.post("/api/customers")
def create_customer(request: CustomerRequest):
    new_id = save_customer(None, request.model_dump())
    return {"message": "Customer created", "customer_id": new_id}


@api.post("/api/chat")
def chat(request: ChatRequest):
    if not get_customer(request.customer_id):
        raise HTTPException(status_code=404, detail="Customer not found")
    iid = start_interaction(request.customer_id)
    try:
        reply, summary = process_customer_message(request.customer_id, request.message)
        finish_interaction(iid, request.customer_id, summary)
        return {"reply": reply, "summary": summary, "customer": get_customer(request.customer_id)}
    except Exception as exc:
        finish_interaction(iid, request.customer_id, "", "Failed", str(exc))
        raise HTTPException(status_code=500, detail=str(exc))


@api.get("/api/whatsapp/webhook")
def whatsapp_webhook_info():
    return {"status": "placeholder",
            "message": "Meta WhatsApp Business credentials and verification are required."}


@api.post("/api/whatsapp/webhook")
def whatsapp_webhook_receive(payload: dict):
    return {"status": "received", "integration": "placeholder",
            "message": "Webhook received; Meta message processing is not configured."}
