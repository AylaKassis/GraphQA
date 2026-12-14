import { Component, inject } from '@angular/core';
import { Router } from '@angular/router';
import { ProductService } from '../product.service';

@Component({
  selector: 'app-product-list',
  templateUrl: './product-list.component.html',
})
export class ProductListComponent {
  private readonly products = inject(ProductService);
  private readonly router = inject(Router);
  items: { id: number; name: string }[] = [];

  load() {
    this.products.list();
  }

  buy(p: { id: number }) {
    this.products.buy(p.id);
  }

  open(p: { id: number }) {
    this.router.navigate(['/products', p.id, 'edit']);
  }
}
