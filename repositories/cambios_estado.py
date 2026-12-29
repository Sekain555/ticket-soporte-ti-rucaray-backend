from database import get_connection

# Listar cambios de estado de un ticket
def listar_cambios_estado(id_ticket):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    sql = "SELECT * FROM cambios_estado WHERE id_ticket = %s ORDER BY fecha_cambio ASC"
    cursor.execute(sql, (id_ticket,))
    cambios = cursor.fetchall()
    cursor.close()
    conn.close()
    return cambios
