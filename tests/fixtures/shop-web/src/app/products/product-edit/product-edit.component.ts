import { Component, inject } from '@angular/core';
import { ProductService } from '../product.service';

@Component({
  selector: 'app-product-edit',
  templateUrl: './product-edit.component.html',
})
export class ProductEditComponent {
  name = '';

  constructor(private products: ProductService) {}

  save() {
    this.products.update(1, { name: this.name });
  }

  onPicked(file: unknown) {
    this.products.uploadImage(1, file);
  }
}
