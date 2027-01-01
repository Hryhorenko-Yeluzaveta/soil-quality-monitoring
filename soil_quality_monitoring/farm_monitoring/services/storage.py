def put_into_storage(devices):
    return devices.exclude(status__in=['STORAGE', 'FAULTY']).update(status='STORAGE')


def bring_back_from_storage(devices):
    return devices.filter(status='STORAGE').update(status='OFFLINE')


def storage_message(action, count, what):
    if action == 'store':
        return f"На зимове зберігання переведено: {count} {what}."
    return f"Повернуто в роботу: {count} {what}. Вони стануть доступними після першого сигналу від пристрою."
