from bson import ObjectId

class NoActiveFileError(Exception):
    pass

def get_active_file():
    # Example logic - tum apna bana sakti ho
    from src.database import files_collection
    file = files_collection.find_one({"status": "active"})
    if not file:
        raise NoActiveFileError("No active file found")
    return file

def convert_objectid(docs):
    for doc in docs:
        if "_id" in doc:
            doc["_id"] = str(doc["_id"])
    return docs
