import mysql.connector as mc

# adjust this if your MySQL password is not empty
cn = mc.connect(
    host="localhost",
    user="root",
    passwd="",  # put your MySQL password here if you set one
    database="CAR"
)

cursor = cn.cursor()

# remove any active rentals
cursor.execute("DELETE FROM rentings")

# mark all cars as available
cursor.execute("""
    UPDATE cars
    SET car_status='AVAILABLE',
        rent_id=NULL,
        latitude=39.9526,
        longitude=-75.1652,
        last_location_at=NOW()
""")

cn.commit()
print("✅ All cars reset to AVAILABLE.")
cn.close()