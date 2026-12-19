import os
from dotenv import load_dotenv
from pymongo import MongoClient
# from database import clint, documents_collection, chats_collection

#load enviorment variables from .env
load_dotenv()

MONGODB_URL = os.getenv("MONGODB_URL")

if not MONGODB_URL:
    raise ValueError("mongodb does not exist")

#create the mongodb clint and select the database
clint = MongoClient(MONGODB_URL)
db = clint["ai-pdf-reader"]

#define our collection
documents_collection = db["document"]
chats_collection = db["chats"]