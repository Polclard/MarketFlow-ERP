# -*- coding: utf-8 -*-
"""
Canonical English → Macedonian translation catalog for MarketFlow ERP.

This module is the single source of truth for the Macedonian interface. The
``make_xliff`` management command renders it to a standards-compliant XLIFF 1.2
file (``locale/mk/LC_MESSAGES/django.xlf``); ``compile_xliff`` turns that XLIFF
into the ``.po`` / ``.mo`` catalog Django loads at runtime.

Keys are the exact English source strings marked with ``{% trans %}`` /
``gettext`` in templates and Python. For ``{% blocktrans %}`` and ``%``-format
messages the placeholders (``%(name)s`` etc.) are part of the key and must be
preserved verbatim in the translation.
"""

TRANSLATIONS = {
    # -- Languages / chrome ------------------------------------------------
    "English": "Англиски",
    "Macedonian": "Македонски",
    "Toggle menu": "Мени",
    "Log out": "Одјава",

    # -- Navigation --------------------------------------------------------
    "Dashboard": "Контролна табла",
    "Point of Sale": "Каса (POS)",
    "Sales": "Продажби",
    "Invoices": "Фактури",
    "Customers": "Клиенти",
    "Inventory": "Залиха",
    "Categories": "Категории",
    "Suppliers": "Добавувачи",
    "Purchase Orders": "Порачки за набавка",
    "Reports": "Извештаи",
    "Users": "Корисници",
    "Audit Log": "Дневник на активности",

    # -- Auth / login ------------------------------------------------------
    "Sign in": "Најави се",
    "Sign in to %(STORE_NAME)s": "Најавете се на %(STORE_NAME)s",
    "Account locked": "Сметката е заклучена",
    "Too many failed sign-in attempts. For your security this account has been "
    "temporarily locked. Please try again later or contact your administrator.":
        "Премногу неуспешни обиди за најава. За ваша безбедност оваа сметка е "
        "привремено заклучена. Обидете се повторно подоцна или контактирајте го "
        "администраторот.",
    "Back to sign in": "Назад кон најава",

    # -- Errors ------------------------------------------------------------
    "Access denied": "Забранет пристап",
    "You don’t have permission to view this page.":
        "Немате дозвола да ја видите оваа страница.",
    "Back to dashboard": "Назад кон контролната табла",
    "Not found": "Не е пронајдено",
    "The page you’re looking for doesn’t exist.":
        "Страницата што ја барате не постои.",
    "Server error": "Грешка на серверот",
    "Something went wrong on our end. Please try again.":
        "Нешто тргна наопаку кај нас. Обидете се повторно.",

    # -- Common actions / labels ------------------------------------------
    "Save": "Зачувај",
    "Save changes": "Зачувај промени",
    "Cancel": "Откажи",
    "Edit": "Измени",
    "Search": "Пребарај",
    "Filter": "Филтрирај",
    "Apply": "Примени",
    "Name": "Име",
    "Email": "Е-пошта",
    "Phone": "Телефон",
    "Status": "Статус",
    "Active": "Активен",
    "Inactive": "Неактивен",
    "Role": "Улога",
    "Username": "Корисничко име",
    "Date": "Датум",
    "Total": "Вкупно",
    "New": "Ново",
    "Details": "Детали",
    "Address": "Адреса",
    "Tax ID": "Даночен број",
    "Contact": "Контакт",
    "From": "Од",
    "To": "До",
    "By": "Од",
    "Type": "Тип",
    "Method": "Начин",
    "Amount": "Износ",
    "Product": "Производ",
    "Products": "Производи",
    "Category": "Категорија",
    "Price": "Цена",
    "Stock": "Залиха",
    "Tax": "Данок",
    "Payment": "Плаќање",
    "Sale": "Продажба",
    "Cashier": "Касиер",
    "Customer": "Клиент",
    "Walk-in": "Готовински клиент",
    "In stock": "На залиха",
    "Reorder at": "Нарачај на",

    # -- Dashboard ---------------------------------------------------------
    "Welcome back, %(name)s": "Добредојде повторно, %(name)s",
    "Sales today": "Продажби денес",
    "transactions": "трансакции",
    "Revenue this month": "Приход овој месец",
    "Since the 1st": "Од 1-ви",
    "Active products": "Активни производи",
    "low on stock": "со ниска залиха",
    "Outstanding invoices": "Неплатени фактури",
    "unpaid": "неплатени",
    "Recent sales": "Неодамнешни продажби",
    "View all": "Прикажи ги сите",
    "No sales yet.": "Сè уште нема продажби.",
    "Open the Point of Sale.": "Отвори ја касата.",
    "Low stock alerts": "Известувања за ниска залиха",
    "All products are well stocked. 🎉": "Сите производи имаат доволна залиха. 🎉",
    "Top products this week": "Најпродавани производи оваа недела",

    # -- Accounts ----------------------------------------------------------
    "My profile": "Мој профил",
    "Manage your contact details and password.":
        "Управувајте со вашите контакт податоци и лозинка.",
    "Contact details": "Контакт податоци",
    "Account": "Сметка",
    "Last login": "Последна најава",
    "Change password": "Промени лозинка",
    "Update password": "Ажурирај лозинка",
    "Employees": "Вработени",
    "Manage staff accounts and their roles.":
        "Управувајте со сметките на вработените и нивните улоги.",
    "Add employee": "Додади вработен",
    "Search users…": "Пребарај корисници…",
    "No users found.": "Не се пронајдени корисници.",
    "Date joined": "Датум на приклучување",
    "Employee": "Вработен",
    "Audit log": "Дневник на активности",
    "Tamper-evident record of security & business events.":
        "Заштитен запис на безбедносни и деловни настани.",
    "All actions": "Сите дејства",
    "When": "Кога",
    "Actor": "Извршител",
    "Action": "Дејство",
    "Target": "Цел",
    "Detail": "Детал",
    "IP": "IP",
    "No audit entries.": "Нема записи во дневникот.",

    # -- Inventory ---------------------------------------------------------
    "Your full product catalogue and stock levels.":
        "Вашиот целосен каталог на производи и нивоа на залиха.",
    "Add product": "Додади производ",
    "Search name, SKU, barcode…": "Пребарај по име, шифра, баркод…",
    "All categories": "Сите категории",
    "Low stock only": "Само ниска залиха",
    "Out of stock": "Нема на залиха",
    "Low": "Ниска",
    "No products found.": "Не се пронајдени производи.",
    "SKU": "Шифра",
    "Barcode": "Баркод",
    "Deactivate this product?": "Да се деактивира овој производ?",
    "Activate this product?": "Да се активира овој производ?",
    "Deactivate": "Деактивирај",
    "Activate": "Активирај",
    "Sale price": "Продажна цена",
    "Cost price": "Набавна цена",
    "Margin": "Маржа",
    "Stock value": "Вредност на залиха",
    "At cost": "По набавна цена",
    "Unit": "Единица",
    "Reorder level": "Праг за нарачка",
    "Created": "Создадено",
    "Recent stock movements": "Неодамнешни движења на залиха",
    "Change": "Промена",
    "After": "Потоа",
    "Ref": "Реф.",
    "No movements yet.": "Сè уште нема движења.",
    "Save product": "Зачувај производ",
    "Adjust stock": "Прилагоди залиха",
    "%(name)s — currently %(qty)s %(unit)s on hand.":
        "%(name)s — тековно %(qty)s %(unit)s на залиха.",
    "Save adjustment": "Зачувај прилагодување",
    "Organise your product catalogue.": "Организирајте го вашиот каталог на производи.",
    "Add category": "Додади категорија",
    "No categories yet.": "Сè уште нема категории.",
    "Edit category": "Измени категорија",
    "New category": "Нова категорија",

    # -- Purchasing --------------------------------------------------------
    "Vendors you buy stock from.": "Добавувачи од кои купувате стока.",
    "Add supplier": "Додади добавувач",
    "Search suppliers…": "Пребарај добавувачи…",
    "No suppliers yet.": "Сè уште нема добавувачи.",
    "Supplier": "Добавувач",
    "Recent purchase orders": "Неодамнешни порачки за набавка",
    "PO": "ПН",
    "No purchase orders yet.": "Сè уште нема порачки за набавка.",
    "Purchase orders": "Порачки за набавка",
    "Order stock from your suppliers.": "Нарачајте стока од вашите добавувачи.",
    "New order": "Нова порачка",
    "All statuses": "Сите статуси",
    "Order date": "Датум на порачка",
    "Purchase order": "Порачка за набавка",
    "%(supplier)s · ordered %(date)s": "%(supplier)s · нарачано %(date)s",
    "Mark ordered": "Означи како нарачано",
    "Receive all items into stock? This updates inventory.":
        "Да се примат сите ставки во залиха? Ова ја ажурира залихата.",
    "Receive into stock": "Прими во залиха",
    "Cancel this purchase order?": "Да се откаже оваа порачка за набавка?",
    "Line items": "Ставки",
    "Quantity": "Количина",
    "Unit cost": "Единечна цена",
    "Line total": "Вкупно за ставка",
    "No items on this order.": "Нема ставки во оваа порачка.",
    "Notes:": "Белешки:",
    "Received %(date)s by %(who)s.": "Примено %(date)s од %(who)s.",
    "Order details": "Детали за порачка",
    "Add a line for each product; use “Add another product” for more rows. A "
    "product can be added once — edit its quantity to combine. Blank rows are "
    "ignored.":
        "Додајте ред за секој производ; користете „Додади уште производ“ за повеќе "
        "редови. Производ може да се додаде еднаш — изменете ја количината за да ги "
        "комбинирате. Празните редови се игнорираат.",
    "Add another product": "Додади уште производ",
    "Remove": "Отстрани",
    "Remove product": "Отстрани производ",
    "Save order": "Зачувај порачка",

    # -- Sales / POS -------------------------------------------------------
    "Search a product or scan a barcode to start a sale.":
        "Пребарајте производ или скенирајте баркод за да започнете продажба.",
    "Current sale": "Тековна продажба",
    "Cart is empty. Add products to begin.":
        "Кошничката е празна. Додадете производи за да започнете.",
    "Subtotal": "Меѓузбир",
    "Discount": "Попуст",
    "Change due": "Кусур за враќање",
    "Search products by name, SKU or barcode…":
        "Пребарај производи по име, шифра или баркод…",
    "Complete sale": "Заврши продажба",
    # POS client-side (JavaScript) strings. {qty}/{name} are filled in the browser.
    "Add": "Додади",
    "No matching products.": "Нема пронајдени производи.",
    "Search failed. Try again.": "Пребарувањето не успеа. Обидете се повторно.",
    "{name} is out of stock.": "{name} го нема на залиха.",
    "Only {qty} of {name} in stock.": "Само {qty} од {name} на залиха.",
    "Only {qty} in stock.": "Само {qty} на залиха.",
    "Add at least one product before completing the sale.":
        "Додадете барем еден производ пред да ја завршите продажбата.",
    "Every completed and voided transaction.":
        "Секоја завршена и поништена трансакција.",
    "Open POS": "Отвори каса",
    "Search sale # or customer…": "Пребарај бр. на продажба или клиент…",
    "No sales found.": "Не се пронајдени продажби.",
    "Receipt %(n)s": "Сметка %(n)s",
    "Receipt": "Сметка",
    "Invoice": "Фактура",
    "Items": "Ставки",
    "Qty": "Кол.",
    "Unit price": "Единечна цена",
    "Amount tendered": "Даден износ",
    "Change given": "Вратен кусур",
    "Void sale": "Поништи продажба",
    "Voiding returns all items to stock and cannot be undone.":
        "Поништувањето ги враќа сите ставки во залиха и е неповратно.",
    "Void this sale and restore stock?":
        "Да се поништи оваа продажба и да се врати залихата?",
    "This sale was voided %(date)s by %(who)s. Reason: %(reason)s":
        "Оваа продажба беше поништена %(date)s од %(who)s. Причина: %(reason)s",
    "Sales receipt": "Сметка за продажба",
    "Back to sale": "Назад кон продажба",
    "New sale": "Нова продажба",
    "Paid (%(method)s)": "Платено (%(method)s)",
    "Thank you for shopping with us!": "Ви благодариме за купувањето!",
    "Receipts and outstanding balances.": "Сметки и неплатени салда.",
    "Search invoice # or name…": "Пребарај бр. на фактура или име…",
    "Billed to": "Фактурирано на",
    "Issued": "Издадено",
    "Balance": "Салдо",
    "No invoices found.": "Не се пронајдени фактури.",
    "Issued %(issued)s": "Издадено %(issued)s",
    "due %(due)s": "рок %(due)s",
    "Summary": "Преглед",
    "Paid": "Платено",
    "Balance due": "Салдо за плаќање",
    "Payments": "Плаќања",
    "No payments recorded.": "Нема евидентирани плаќања.",
    "Record payment": "Евидентирај плаќање",
    "Regulars and account customers.": "Редовни клиенти и клиенти на кредит.",
    "Add customer": "Додади клиент",
    "Search customers…": "Пребарај клиенти…",
    "No customers yet.": "Сè уште нема клиенти.",
    "Recent purchases": "Неодамнешни купувања",
    "No purchases yet.": "Сè уште нема купувања.",

    # -- Loyalty / store card ----------------------------------------------
    "Store card": "Продавничка картичка",
    "Card number": "Број на картичка",
    "Points balance": "Салдо на поени",
    "points": "поени",
    "Points": "Поени",
    "1 point = 1 денар. Points can be redeemed at the register.":
        "1 поен = 1 денар. Поените може да се искористат на каса.",
    "Store-card points": "Поени од картичка",
    "Amount due": "За плаќање",
    "Points to use": "Поени за користење",
    "Store-card points to redeem — 1 point pays 1 денар. Leave at 0 to keep them for later.":
        "Поени од картичка за искористување — 1 поен плаќа 1 денар. Оставете 0 за да ги задржите.",
    "Paid with points": "Платено со поени",
    "Points used": "Искористени поени",
    "Points earned": "Освоени поени",
    # POS client-side (JavaScript). {points} is filled in the browser.
    "{points} points on card (1 point = 1 денар)":
        "{points} поени на картичка (1 поен = 1 денар)",
    "This customer has no store-card points.":
        "Овој клиент нема поени на картичка.",

    # -- Reports -----------------------------------------------------------
    "Overview": "Преглед",
    "Top products": "Најпродавани производи",
    "Profit": "Профит",
    "Inventory report": "Извештај за залиха",
    "Profit report": "Извештај за профит",
    "Reports & analytics": "Извештаи и аналитика",
    "Understand how your store is performing.":
        "Разберете како работи вашата продавница.",
    "Sales report": "Извештај за продажби",
    "Revenue over time & payment mix":
        "Приход низ време и структура на плаќања",
    "Best sellers by revenue": "Најпродавани според приход",
    "Inventory valuation": "Вреднување на залиха",
    "Stock value & low stock": "Вредност на залиха и ниска залиха",
    "Estimated gross margin": "Проценета бруто маржа",
    "Revenue": "Приход",
    "sales": "продажби",
    "Average sale": "Просечна продажба",
    "Tax collected": "Наплатен данок",
    "Discounts given": "Дадени попусти",
    "Daily revenue": "Дневен приход",
    "No sales in this period.": "Нема продажби во овој период.",
    "By payment method": "Според начин на плаќање",
    "No data.": "Нема податоци.",
    "Units sold": "Продадени единици",
    "Share": "Удел",
    "Current stock position.": "Тековна состојба на залиха.",
    "Stock value (cost)": "Вредност на залиха (набавна)",
    "Retail value": "Малопродажна вредност",
    "Potential margin": "Потенцијална маржа",
    "Stock value by category": "Вредност на залиха по категорија",
    "Value (cost)": "Вредност (набавна)",
    "Uncategorised": "Без категорија",
    "No products.": "Нема производи.",
    "Low & out of stock": "Ниска и без залиха",
    "Everything is well stocked. 🎉": "Сè има доволна залиха. 🎉",
    "Net revenue": "Нето приход",
    "Excl. tax": "Без данок",
    "Cost of goods": "Набавна вредност",
    "At current cost price": "По тековна набавна цена",
    "Gross profit": "Бруто профит",
    "Gross profit is estimated as net revenue (excluding tax) minus the current "
    "cost price of the items sold. Tax collected in this period: %(tax)s.":
        "Бруто профитот е проценет како нето приход (без данок) минус тековната "
        "набавна цена на продадените производи. Наплатен данок во овој период: "
        "%(tax)s.",

    # -- Model choices: roles ---------------------------------------------
    "Owner / Administrator": "Сопственик / Администратор",
    "Store manager": "Менаџер на продавница",
    "Cashier": "Касиер",
    "Stock clerk": "Магационер",
    "Accountant": "Сметководител",

    # -- Model choices: audit actions -------------------------------------
    "Login": "Најава",
    "Failed login": "Неуспешна најава",
    "Logout": "Одјава",
    "Account lockout": "Заклучување сметка",
    "Create": "Создавање",
    "Update": "Ажурирање",
    "Delete": "Бришење",
    "Stock adjustment": "Прилагодување на залиха",
    "Sale completed": "Завршена продажба",
    "Sale voided": "Поништена продажба",
    "Payment recorded": "Евидентирано плаќање",
    "Purchase order received": "Примена порачка за набавка",

    # -- Model choices: units ---------------------------------------------
    "Each": "Парче",
    "Kilogram": "Килограм",
    "Gram": "Грам",
    "Liter": "Литар",
    "Milliliter": "Милилитар",
    "Pack": "Пакување",

    # -- Model choices: stock movement / statuses -------------------------
    "Stock in": "Влез на залиха",
    "Stock out": "Излез на залиха",
    "Adjustment": "Прилагодување",
    "Draft": "Нацрт",
    "Ordered": "Нарачано",
    "Received": "Примено",
    "Cancelled": "Откажано",
    "Completed": "Завршено",
    "Voided": "Поништено",
    "Cash": "Готовина",
    "Card": "Картичка",
    "Mobile / wallet": "Мобилен / паричник",
    "Store credit (pay later)": "Кредит во продавница (подоцнежно плаќање)",
    "Store card points": "Поени од картичка",
    "Unpaid": "Неплатено",
    "Partially paid": "Делумно платено",

    # -- Model field labels / help ----------------------------------------
    "name": "име",
    "name (Macedonian)": "име (македонски)",
    "description": "опис",
    "description (Macedonian)": "опис (македонски)",
    "active": "активен",
    "category": "категорија",
    "categories": "категории",
    "unit": "единица",
    "role": "улога",
    "Internal stock-keeping unit. Must be unique.":
        "Внатрешна шифра на артикл. Мора да биде уникатна.",
    "Determines which parts of the system this employee can access.":
        "Одредува кои делови од системот може да ги користи овој вработен.",

    # -- Form labels / placeholders ---------------------------------------
    "Walk-in customer": "Готовински клиент",
    "Payment due (credit sales)": "Рок за плаќање (продажба на кредит)",
    "Percentage off the price. The amount is subtracted automatically.": "Процент од цената. Износот се одзема автоматски.",
    "Filled in automatically with the amount due. Change it only if the customer hands over a different amount.": "Се пополнува автоматски со финалната цена. Променете го само ако клиентот даде различен износ.",
    "Reason for voiding this sale": "Причина за поништување на оваа продажба",
    "Counted quantity on hand": "Изброена количина на залиха",
    "e.g. stock take, damage, spoilage": "пр. попис, оштетување, расипување",
    "Reason": "Причина",
    "Tax rate": "Даночна стапка",
    "Contact person": "Лице за контакт",
    "Notes": "Белешки",
    "Expected date": "Очекуван датум",
    "Payment method": "Начин на плаќање",
    "Reference": "Референца",
    "Image": "Слика",
    "Product Image": "Слика на производ",

    # -- Form field help text ---------------------------------------------
    "Scannable barcode (EAN/UPC). Optional but must be unique.":
        "Баркод за скенирање (EAN/UPC). Изборно, но мора да биде уникатен.",
    "What the store pays per unit.": "Колку продавницата плаќа по единица.",
    "Retail price per unit (before tax).":
        "Малопродажна цена по единица (пред данок).",
    "Sales tax percentage applied at checkout (e.g. 8.50).":
        "Процент на данок на промет што се применува при наплата (пр. 8.50).",
    "Trigger a low-stock alert at or below this quantity.":
        "Активирај известување за ниска залиха на или под оваа количина.",
    "Deactivate instead of deleting to preserve sales history.":
        "Деактивирајте наместо да бришете за да се зачува историјата на продажби.",

    # -- Pagination --------------------------------------------------------
    "Prev": "Претходна",
    "Next": "Следна",
    "Pagination": "Пагинација",
    "First page": "Прва страница",
    "Last page": "Последна страница",
    "Showing %(start)s–%(end)s of %(total)s":
        "Прикажани %(start)s–%(end)s од %(total)s",

    # -- Search / autocomplete --------------------------------------------
    "Search categories…": "Пребарај категории…",
    "No categories found.": "Не се пронајдени категории.",
    "No matches": "Нема совпаѓања",
    "Search product by name, SKU or barcode…":
        "Пребарај производ по име, шифра или баркод…",
    "Search customer by name, email or phone…":
        "Пребарај клиент по име, е-пошта или телефон…",
    "View all %(low_stock_count)s low-stock products":
        "Прикажи ги сите %(low_stock_count)s производи со ниска залиха",

    # -- POS client-side (JavaScript) -------------------------------------
    "in stock": "на залиха",

    # -- Flash messages ----------------------------------------------------
    "Your profile has been updated.": "Вашиот профил е ажуриран.",
    "Your password has been changed.": "Вашата лозинка е променета.",
    "User “%(u)s” created.": "Корисникот „%(u)s“ е создаден.",
    "User “%(u)s” updated.": "Корисникот „%(u)s“ е ажуриран.",
    "Edit %(u)s": "Измени %(u)s",
    "Edit %(n)s": "Измени %(n)s",
    "Supplier created.": "Добавувачот е создаден.",
    "Supplier updated.": "Добавувачот е ажуриран.",
    "Purchase order %(n)s created.": "Порачката за набавка %(n)s е создадена.",
    "New purchase order": "Нова порачка за набавка",
    "Only draft purchase orders can be edited.":
        "Само нацрт-порачки може да се менуваат.",
    "Purchase order %(n)s updated.": "Порачката за набавка %(n)s е ажурирана.",
    "Purchase order %(n)s received into stock.":
        "Порачката за набавка %(n)s е примена во залиха.",
    "Purchase order %(n)s cancelled.": "Порачката за набавка %(n)s е откажана.",
    "Only draft orders can be marked as ordered.":
        "Само нацрт-порачки може да се означат како нарачани.",
    "Add at least one item before ordering.":
        "Додадете барем една ставка пред нарачување.",
    "Purchase order %(n)s marked as ordered.":
        "Порачката за набавка %(n)s е означена како нарачана.",
    "Category created.": "Категоријата е создадена.",
    "Category updated.": "Категоријата е ажурирана.",
    "Product “%(n)s” created.": "Производот „%(n)s“ е создаден.",
    "Product “%(n)s” updated.": "Производот „%(n)s“ е ажуриран.",
    "activated": "активиран",
    "deactivated": "деактивиран",
    "Product “%(n)s” %(s)s.": "Производот „%(n)s“ е %(s)s.",
    "No change — counted quantity matched stock.":
        "Нема промена — изброената количина се совпаѓа со залихата.",
    "Stock for “%(n)s” set to %(q)s.":
        "Залихата за „%(n)s“ е поставена на %(q)s.",
    "The cart data was invalid. Please try again.":
        "Податоците за кошничката се неважечки. Обидете се повторно.",
    "Please correct the payment details and retry.":
        "Исправете ги деталите за плаќање и обидете се повторно.",
    "Sale %(n)s completed.": "Продажбата %(n)s е завршена.",
    "A reason is required to void a sale.":
        "Потребна е причина за поништување продажба.",
    "Sale %(n)s voided and stock restored.":
        "Продажбата %(n)s е поништена и залихата е вратена.",
    "Please enter a valid payment amount.":
        "Внесете важечки износ за плаќање.",
    "Payment recorded.": "Плаќањето е евидентирано.",

    # -- Sale / payment validation errors (shown to the cashier) ----------
    "Cannot complete a sale with an empty cart.":
        "Не може да се заврши продажба со празна кошничка.",
    "Discount cannot be negative.": "Попустот не може да биде негативен.",
    "Amount tendered cannot be negative.": "Дадениот износ не може да биде негативен.",
    "Malformed cart line.": "Неисправна ставка во кошничката.",
    "Quantities must be greater than zero.":
        "Количините мора да бидат поголеми од нула.",
    "Product %(id)s is unavailable.": "Производот %(id)s е недостапен.",
    "Not enough stock for %(name)s: have %(have)s, requested %(qty)s.":
        "Нема доволно залиха за %(name)s: имате %(have)s, побарано %(qty)s.",
    "Discount cannot exceed the sale total.":
        "Попустот не може да го надмине вкупниот износ на продажбата.",
    "Amount tendered (%(tendered)s) is less than the total due (%(total)s).":
        "Дадениот износ (%(tendered)s) е помал од вкупниот за плаќање (%(total)s).",
    "Amount tendered (%(tendered)s) is less than the amount due (%(due)s).":
        "Дадениот износ (%(tendered)s) е помал од износот за плаќање (%(due)s).",
    "Points redeemed cannot be negative.":
        "Искористените поени не може да бидат негативни.",
    "A customer with a store card is required to redeem points.":
        "Потребен е клиент со картичка за да се искористат поени.",
    "Not enough points on the card: available %(have)s, requested %(want)s.":
        "Нема доволно поени на картичката: достапни %(have)s, побарани %(want)s.",
    "Cannot redeem more points (%(points)s) than the sale total (%(total)s).":
        "Не може да се искористат повеќе поени (%(points)s) од вкупната продажба (%(total)s).",
    "Select a customer with a store card to redeem points.":
        "Изберете клиент со картичка за да искористите поени.",
    "This sale has already been voided.": "Оваа продажба е веќе поништена.",
    "Payment amount must be greater than zero.":
        "Износот за плаќање мора да биде поголем од нула.",
    "Cannot record a payment against a voided sale.":
        "Не може да се евидентира плаќање за поништена продажба.",
    "Payment exceeds the outstanding balance (%(balance)s).":
        "Плаќањето го надминува преостанатото салдо (%(balance)s).",
    "Customer created.": "Клиентот е создаден.",
    "Customer updated.": "Клиентот е ажуриран.",

    # -- Form / service validation errors ---------------------------------
    "Sale price is below cost price — this product would sell at a loss.":
        "Продажната цена е под набавната цена — овој производ би се продавал со загуба.",
    "You cannot deactivate your own account.":
        "Не можете да ја деактивирате сопствената сметка.",
    "You cannot change your own Owner role.":
        "Не можете да ја промените сопствената улога на сопственик.",
    "Enter a valid phone number.": "Внесете важечки телефонски број.",
    "Stock movement quantity cannot be zero.":
        "Количината на движење на залиха не може да биде нула.",
    "Adjusted quantity cannot be negative.":
        "Прилагодената количина не може да биде негативна.",
    "Not enough stock for %(name)s: have %(have)s, need %(delta)s.":
        "Нема доволно залиха за %(name)s: имате %(have)s, потребно %(delta)s.",
    "This purchase order has already been received.":
        "Оваа порачка за набавка е веќе примена.",
    "A cancelled purchase order cannot be received.":
        "Откажана порачка за набавка не може да се прими.",
    "Cannot receive a purchase order with no line items.":
        "Не може да се прими порачка за набавка без ставки.",
    "This purchase order can no longer be cancelled.":
        "Оваа порачка за набавка не може повеќе да се откаже.",
    "Invalid numeric value for %(field)s.":
        "Неважечка бројчена вредност за %(field)s.",

    # -- Django built-in strings not covered by Django's own mk catalog ---
    "The two password fields didn’t match.":
        "Двете полиња за лозинка не се совпаѓаат.",
    "Your password can’t be too similar to your other personal information.":
        "Вашата лозинка не смее да биде премногу слична со другите ваши лични податоци.",
    "Your password can’t be a commonly used password.":
        "Вашата лозинка не смее да биде често користена лозинка.",
    "Your password can’t be entirely numeric.":
        "Вашата лозинка не смее да биде составена само од бројки.",

    # -- Cash drawer / till sessions --------------------------------------
    # Navigation & page chrome
    "Cash Drawer": "Фиока за пари",
    "Cash drawer": "Фиока за пари",
    "Till sessions and end-of-day Z reports.":
        "Сесии на каса и Z извештаи на крајот на денот.",
    "Z report": "Z извештај",

    # Till session status / cash-movement type (model choices)
    "Open": "Отворена",
    "Closed": "Затворена",
    "Paid in": "Уплата",
    "Paid out": "Исплата",

    # Audit log actions
    "Till session opened": "Отворена сесија на каса",
    "Till session closed": "Затворена сесија на каса",
    "Cash paid in/out": "Готовина уплатена/исплатена",

    # Session list
    "Go to open session": "Оди на отворената сесија",
    "Open till session": "Отвори сесија на каса",
    "You have an open session %(n)s on %(r)s since %(t)s.":
        "Имате отворена сесија %(n)s на %(r)s од %(t)s.",
    "Open it": "Отвори ја",
    "Session": "Сесија",
    "Register": "Каса",
    "Opened": "Отворена",
    "Over / short": "Вишок / недостаток",
    "No till sessions yet.": "Сè уште нема сесии на каса.",

    # Open-session form / page
    "Open session": "Отвори сесија",
    "Count the cash you start the drawer with.":
        "Изброј ја готовината со која ја започнувате фиоката.",
    "Opening float": "Почетна готовина",
    "Which till this session is for.": "За која каса е оваа сесија.",
    "Cash placed in the drawer to make change.":
        "Готовина ставена во фиоката за враќање кусур.",
    "Note": "Белешка",
    "Optional": "Изборно",

    # Z report / session detail
    "Opened %(t)s": "Отворена %(t)s",
    "closed %(t)s by %(who)s": "затворена %(t)s од %(who)s",
    "Print": "Печати",
    "Drawer was short by %(amt)s at close.":
        "Фиоката имаше недостаток од %(amt)s при затворањето.",
    "Drawer was over by %(amt)s at close.":
        "Фиоката имаше вишок од %(amt)s при затворањето.",
    "Drawer balanced exactly at close.":
        "Фиоката се совпадна точно при затворањето.",
    "Gross sales": "Бруто продажби",
    "Expected cash": "Очекувана готовина",
    "Discounts": "Попусти",
    "counted": "изброено",
    "Cash reconciliation": "Усогласување на готовина",
    "Cash from sales": "Готовина од продажби",
    "Cash tendered": "Дадена готовина",
    "Less change given": "Минус вратен кусур",
    "Expected in drawer": "Очекувано во фиоката",
    "Counted": "Изброено",
    "counted at close": "изброено при затворањето",
    "Tender breakdown": "Преглед по начин на плаќање",
    "Tender": "Начин на плаќање",
    "Count": "Број",
    "No sales in this session.": "Нема продажби во оваа сесија.",
    "Voids": "Поништувања",
    "Points earned / used": "Освоени / искористени поени",
    "Cash in / out": "Готовина влез / излез",
    "Time": "Време",
    "No cash movements recorded.": "Нема евидентирани готовински движења.",
    "Record cash in / out": "Евидентирај готовина влез / излез",
    "Record movement": "Евидентирај движење",
    "Close session": "Затвори сесија",
    "Count the cash in the drawer and enter the total to close and reconcile.":
        "Изброј ја готовината во фиоката и внеси го вкупниот износ за затворање и усогласување.",
    "Close this till session? This cannot be undone.":
        "Да се затвори оваа сесија на каса? Ова е неповратно.",
    "Sales in this session": "Продажби во оваа сесија",

    # Close / cash-movement forms
    "Counted cash": "Изброена готовина",
    "The total cash you counted in the drawer.":
        "Вкупната готовина што ја изброивте во фиоката.",
    "Reason for any difference, etc.": "Причина за евентуална разлика, итн.",
    "e.g. float top-up, supplier paid":
        "пр. дополнување готовина, платено на добавувач",

    # POS drawer banner
    "Till session %(n)s open on %(r)s. Sales are tracked to your drawer.":
        "Сесијата на каса %(n)s е отворена на %(r)s. Продажбите се следат на вашата фиока.",
    "View / close": "Прегледај / затвори",
    "No till session open. Cash sales won't be tracked to a drawer.":
        "Нема отворена сесија на каса. Готовинските продажби нема да се следат на фиока.",

    # Flash messages (views)
    "You already have an open till session.":
        "Веќе имате отворена сесија на каса.",
    "Till session %(n)s opened.": "Сесијата на каса %(n)s е отворена.",
    "Till session %(n)s closed.": "Сесијата на каса %(n)s е затворена.",
    "Enter the counted cash amount to close.":
        "Внесете ја изброената готовина за да затворите.",
    "Please enter a valid cash movement.":
        "Внесете важечко готовинско движење.",
    "Cash movement recorded.": "Готовинското движење е евидентирано.",

    # Audit log detail formats (views)
    "Opening float %(float)s on %(register)s.":
        "Почетна готовина %(float)s на %(register)s.",
    "Counted %(counted)s, expected %(expected)s, over/short %(diff)s.":
        "Изброено %(counted)s, очекувано %(expected)s, вишок/недостаток %(diff)s.",
    "%(type)s %(amount)s: %(reason)s": "%(type)s %(amount)s: %(reason)s",

    # Service-layer validation errors (till sessions)
    "Opening float cannot be negative.":
        "Почетната готовина не може да биде негативна.",
    "You already have an open till session. Close it before opening another.":
        "Веќе имате отворена сесија на каса. Затворете ја пред да отворите нова.",
    "Cannot record cash movements on a closed till session.":
        "Не може да се евидентираат готовински движења на затворена сесија на каса.",
    "Invalid cash movement type.": "Неважечки тип на готовинско движење.",
    "Cash movement amount must be greater than zero.":
        "Износот на готовинското движење мора да биде поголем од нула.",
    "A reason is required for a cash movement.":
        "Потребна е причина за готовинско движење.",
    "This till session is already closed.":
        "Оваа сесија на каса е веќе затворена.",
    "Counted amount cannot be negative.":
        "Изброениот износ не може да биде негативен.",
}
