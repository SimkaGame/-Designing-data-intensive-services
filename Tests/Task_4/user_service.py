def get_user_age(user_id):
    raise NotImplementedError("Здесь должен быть запрос к внешнему API")


def is_adult(user_id):
    age = get_user_age(user_id)

    return age >= 18