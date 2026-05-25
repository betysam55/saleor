from decimal import Decimal

from django.db.models.aggregates import Sum

from ...order.models import OrderLine
from ...product.models import ProductVariantChannelListing
from ..management import deactivate_preorder_for_variant
from ..models import Allocation, PreorderAllocation, Stock


def test_deactivate_preorder_for_variant(
    preorder_variant_global_and_channel_threshold,
    preorder_allocation,
    shipping_method_channel_PLN,
):
    variant = preorder_variant_global_and_channel_threshold
    order = preorder_allocation.order_line.order
    order.shipping_method = shipping_method_channel_PLN
    order.save(update_fields=["shipping_method"])

    channel_listings_id = ProductVariantChannelListing.objects.filter(
        variant_id=variant.pk
    ).values_list("id", flat=True)
    preorder_allocations_before = PreorderAllocation.objects.filter(
        product_variant_channel_listing_id__in=channel_listings_id
    ).count()
    assert preorder_allocations_before > 0

    allocations_before = Allocation.objects.filter(
        stock__product_variant_id=variant.pk
    ).count()
    # Allocations and stocks will be created
    assert variant.stocks.count() == 0

    deactivate_preorder_for_variant(variant)

    assert (
        PreorderAllocation.objects.filter(
            product_variant_channel_listing_id__in=channel_listings_id
        ).count()
        == 0
    )
    assert (
        Allocation.objects.filter(stock__product_variant_id=variant.pk).count()
        == allocations_before + preorder_allocations_before
    )

    variant.refresh_from_db()

    stock = variant.stocks.first()
    assert (
        stock.quantity_allocated
        == stock.allocations.aggregate(Sum("quantity_allocated"))[
            "quantity_allocated__sum"
        ]
    )
    assert variant.is_preorder is False
    assert variant.preorder_global_threshold is None
    assert variant.preorder_end_date is None

    channel_listings = ProductVariantChannelListing.objects.filter(
        variant_id=variant.pk
    )
    for channel_listing in channel_listings:
        assert channel_listing.preorder_quantity_threshold is None


def test_deactivate_preorder_for_variant_order_without_shipping_method(
    preorder_variant_global_and_channel_threshold,
    preorder_allocation,
):
    """When order has no shiping method set,
    use warehouse based on country from address."""
    variant = preorder_variant_global_and_channel_threshold
    order = preorder_allocation.order_line.order
    assert order.shipping_method is None

    channel_listings_id = ProductVariantChannelListing.objects.filter(
        variant_id=variant.pk
    ).values_list("id", flat=True)
    preorder_allocations_before = PreorderAllocation.objects.filter(
        product_variant_channel_listing_id__in=channel_listings_id
    ).count()
    assert preorder_allocations_before > 0

    allocations_before = Allocation.objects.filter(
        stock__product_variant_id=variant.pk
    ).count()

    deactivate_preorder_for_variant(variant)

    assert (
        PreorderAllocation.objects.filter(
            product_variant_channel_listing_id__in=channel_listings_id
        ).count()
        == 0
    )
    assert (
        Allocation.objects.filter(stock__product_variant_id=variant.pk).count()
        == allocations_before + preorder_allocations_before
    )


def test_deactivate_preorder_for_variant_existing_stock(
    preorder_variant_global_and_channel_threshold,
    preorder_allocation,
    shipping_method_channel_PLN,
    warehouse,
):
    variant = preorder_variant_global_and_channel_threshold
    order = preorder_allocation.order_line.order
    order.shipping_method = shipping_method_channel_PLN
    order.save(update_fields=["shipping_method"])

    stock = Stock.objects.create(
        warehouse=warehouse, product_variant=variant, quantity=0
    )

    channel_listings_id = ProductVariantChannelListing.objects.filter(
        variant_id=variant.pk
    ).values_list("id", flat=True)
    preorder_allocations_before = PreorderAllocation.objects.filter(
        product_variant_channel_listing_id__in=channel_listings_id
    ).count()
    assert preorder_allocations_before > 0

    allocations_before = Allocation.objects.filter(
        stock__product_variant_id=variant.pk
    ).count()

    # Existing stock will be used
    assert variant.stocks.count() > 0

    deactivate_preorder_for_variant(variant)
    stock.refresh_from_db()

    assert (
        PreorderAllocation.objects.filter(
            product_variant_channel_listing_id__in=channel_listings_id
        ).count()
        == 0
    )
    assert (
        Allocation.objects.filter(stock__product_variant_id=variant.pk).count()
        == allocations_before + preorder_allocations_before
    )
    assert (
        stock.quantity_allocated
        == stock.allocations.aggregate(Sum("quantity_allocated"))[
            "quantity_allocated__sum"
        ]
    )


def test_deactivate_preorder_for_variant_multiple_allocations_stock_levels(
    preorder_variant_global_and_channel_threshold,
    preorder_allocation,
    shipping_method_channel_PLN,
    warehouse,
):
    """Validate stock levels when multiple preorder allocations for different
    order lines are converted to regular allocations during deactivation."""
    variant = preorder_variant_global_and_channel_threshold
    order = preorder_allocation.order_line.order
    order.shipping_method = shipping_method_channel_PLN
    order.save(update_fields=["shipping_method"])

    initial_stock_quantity = 20
    stock = Stock.objects.create(
        warehouse=warehouse,
        product_variant=variant,
        quantity=initial_stock_quantity,
    )

    channel_listing = variant.channel_listings.get(
        channel=order.channel,
    )

    second_line_quantity = 5
    second_order_line = OrderLine.objects.create(
        order=order,
        product_name="Preorder Product 2",
        variant_name="Preorder Variant 2",
        product_sku=variant.sku,
        is_shipping_required=True,
        is_gift_card=False,
        quantity=second_line_quantity,
        variant=variant,
        unit_price_net_amount=Decimal("10"),
        unit_price_gross_amount=Decimal("10"),
        total_price_net_amount=Decimal("50"),
        total_price_gross_amount=Decimal("50"),
        undiscounted_unit_price_net_amount=Decimal("10"),
        undiscounted_unit_price_gross_amount=Decimal("10"),
        undiscounted_total_price_net_amount=Decimal("50"),
        undiscounted_total_price_gross_amount=Decimal("50"),
        currency=order.currency,
    )
    second_preorder_allocation = PreorderAllocation.objects.create(
        order_line=second_order_line,
        product_variant_channel_listing=channel_listing,
        quantity=second_line_quantity,
    )

    first_preorder_qty = preorder_allocation.quantity
    total_preorder_qty = first_preorder_qty + second_preorder_allocation.quantity

    channel_listings_id = ProductVariantChannelListing.objects.filter(
        variant_id=variant.pk
    ).values_list("id", flat=True)
    preorder_allocations_before = PreorderAllocation.objects.filter(
        product_variant_channel_listing_id__in=channel_listings_id
    ).count()
    assert preorder_allocations_before == 2

    deactivate_preorder_for_variant(variant)

    # All preorder allocations should be removed
    assert (
        PreorderAllocation.objects.filter(
            product_variant_channel_listing_id__in=channel_listings_id
        ).count()
        == 0
    )

    # Two regular allocations should have been created
    allocations = Allocation.objects.filter(stock__product_variant_id=variant.pk)
    assert allocations.count() == 2

    stock.refresh_from_db()

    # Physical stock quantity must be unchanged
    assert stock.quantity == initial_stock_quantity

    # quantity_allocated must equal the sum of individual allocation records
    allocations_sum = allocations.aggregate(Sum("quantity_allocated"))[
        "quantity_allocated__sum"
    ]
    assert allocations_sum == total_preorder_qty
    assert stock.quantity_allocated == allocations_sum

    # Available stock = physical quantity minus allocated quantity
    available = stock.quantity - stock.quantity_allocated
    assert available == initial_stock_quantity - total_preorder_qty

    # Variant preorder flags must be cleared
    variant.refresh_from_db()
    assert variant.is_preorder is False
    assert variant.preorder_global_threshold is None
    assert variant.preorder_end_date is None

    # Channel listing thresholds must be cleared
    for cl in ProductVariantChannelListing.objects.filter(variant_id=variant.pk):
        assert cl.preorder_quantity_threshold is None
