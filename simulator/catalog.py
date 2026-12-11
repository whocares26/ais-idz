"""A fictional catalog shared by the simulator and synthetic history generator."""
from datetime import date, timedelta

SECTORS = {
    "it": "ИТ и связь",
    "construction": "Строительство",
    "equipment": "Оборудование",
    "logistics": "Логистика",
}
REGIONS = {"center": "Центральный округ", "volga": "Приволжский округ", "ural": "Уральский округ"}
SUBJECTS = {
    "it": ["Сопровождение офисной сети", "Поставка рабочих станций", "Настройка системы резервного копирования"],
    "construction": ["Ремонт фасада", "Обновление системы освещения", "Монтаж входной группы"],
    "equipment": ["Поставка лабораторных весов", "Комплект измерительных приборов", "Поставка складских стеллажей"],
    "logistics": ["Перевозка оборудования", "Организация складского хранения", "Доставка расходных материалов"],
}


def matching_tenders(sectors, region, today=None):
    today = today or date.today()
    rows = []
    for sector, titles in SUBJECTS.items():
        for index, title in enumerate(titles):
            area = tuple(REGIONS)[index]
            if sector in sectors and (region == "all" or region == area):
                rows.append(dict(title=title, buyer=f"Учебный заказчик «Образец {index + 1}»",
                                 price=340000 + index * 190000 + list(SECTORS).index(sector) * 75000,
                                 region=REGIONS[area], deadline=(today + timedelta(days=8 + index * 4)).isoformat()))
    return rows
